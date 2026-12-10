"""
Sync Log Manager - Tracks synchronized events, handles duplicates,
confirmation, and log rotation with SQLite backend.
"""

import sqlite3
import hashlib
import json
import logging
import os
import shutil
import gzip
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from pathlib import Path

logger = logging.getLogger(__name__)


class SyncLogManager:
    """Manages synchronization log with SQLite backend, duplicate detection, and rotation."""

    def __init__(self, config: Dict[str, Any]):
        self.db_path = config.get('sync_db_path', 'sync_log.db')
        self.rotation_size_mb = config.get('sync_log_rotation_size_mb', 10)
        self.retention_days = config.get('sync_log_retention_days', 30)
        self.duplicate_mode = config.get('sync_duplicate_mode', 'prompt')

        self._init_db()
        self._check_rotation()

    def _init_db(self):
        """Initialize SQLite database with required tables."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sync_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_uid TEXT NOT NULL,
                    org_unit_uid TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    status TEXT NOT NULL,  -- 'pending', 'synced', 'failed', 'skipped'
                    target_system TEXT,
                    request_payload TEXT,   -- JSON
                    response_status INTEGER,
                    response_body TEXT,
                    error_message TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    synced_at TIMESTAMP,
                    UNIQUE(event_uid, org_unit_uid, content_hash)
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_sync_lookup
                ON sync_log(event_uid, org_unit_uid)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_sync_status
                ON sync_log(status)
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    completed_at TIMESTAMP,
                    fetched_count INTEGER DEFAULT 0,
                    transformed_count INTEGER DEFAULT 0,
                    sent_count INTEGER DEFAULT 0,
                    skipped_count INTEGER DEFAULT 0,
                    error_count INTEGER DEFAULT 0,
                    mapping_version TEXT,
                    duration_ms INTEGER,
                    result_payload TEXT,
                    correlation_id TEXT
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_runs_status
                ON runs(status)
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    target TEXT NOT NULL,
                    details TEXT,        -- JSON
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    correlation_id TEXT
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_audit_action
                ON audit_log(action)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_audit_created
                ON audit_log(created_at)
            """)
            conn.commit()

    def _check_rotation(self):
        """Check if DB file needs rotation."""
        if not os.path.exists(self.db_path):
            return

        size_mb = os.path.getsize(self.db_path) / (1024 * 1024)
        if size_mb >= self.rotation_size_mb:
            self._rotate_db()
        self._cleanup_old_rotations()

    def _rotate_db(self):
        """Rotate the current DB file."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        rotated_path = f"{self.db_path}.{timestamp}"

        logger.info(f"Rotating sync log: {self.db_path} -> {rotated_path} ({os.path.getsize(self.db_path)/1024/1024:.1f}MB)")
        shutil.move(self.db_path, rotated_path)

        # Compress
        try:
            with open(rotated_path, 'rb') as f_in:
                with gzip.open(f"{rotated_path}.gz", 'wb') as f_out:
                    shutil.copyfileobj(f_in, f_out)
            os.remove(rotated_path)
            logger.info(f"Compressed rotated log: {rotated_path}.gz")
        except Exception as e:
            logger.warning(f"Failed to compress rotated log: {e}")

        # Recreate empty DB
        self._init_db()

    def _cleanup_old_rotations(self):
        """Remove rotated logs older than retention_days."""
        cutoff = datetime.now() - timedelta(days=self.retention_days)
        db_dir = os.path.dirname(self.db_path) or '.'
        db_name = os.path.basename(self.db_path)

        for fname in os.listdir(db_dir):
            if fname.startswith(f"{db_name}.") and fname.endswith('.gz'):
                try:
                    ts_str = fname[len(db_name)+1:-3]
                    ts = datetime.strptime(ts_str, '%Y%m%d_%H%M%S')
                    if ts < cutoff:
                        os.remove(os.path.join(db_dir, fname))
                        logger.info(f"Removed old rotated log: {fname}")
                except (ValueError, OSError):
                    continue

    def compute_content_hash(self, event: Dict[str, Any]) -> str:
        """Compute hash of event content for change detection."""
        relevant = {
            'event': event.get('event'),
            'orgUnit': event.get('orgUnit'),
            'program': event.get('program'),
            'programStage': event.get('programStage'),
            'dataValues': event.get('dataValues'),
            'status': event.get('status'),
        }
        content = json.dumps(relevant, sort_keys=True, separators=(',', ':'))
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def check_duplicate(self, event: Dict[str, Any], org_unit_uid: str) -> Optional[Dict[str, Any]]:
        """Check if event was already synced. Returns existing sync info if duplicate."""
        event_uid = event.get('event')
        content_hash = self.compute_content_hash(event)

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT * FROM sync_log
                WHERE event_uid = ? AND org_unit_uid = ?
                ORDER BY created_at DESC LIMIT 1
            """, (event_uid, org_unit_uid))
            row = cursor.fetchone()

            if row:
                existing = dict(row)
                existing['content_changed'] = existing['content_hash'] != content_hash
                if existing['content_changed']:
                    existing['new_hash'] = content_hash
                return existing
        return None

    def prompt_duplicate_action(self, event: Dict[str, Any], existing: Dict[str, Any]) -> str:
        """Prompt user for action on duplicate."""
        event_uid = event.get('event')
        status = existing['status']
        synced_at = existing.get('synced_at', 'N/A')
        content_changed = existing.get('content_changed', False)

        print(f"\n{'='*60}")
        print(f"DUPLICAT DÉTECTÉ - Event: {event_uid}")
        print(f"{'='*60}")
        print(f"  Statut précédent: {status}")
        print(f"  Dernière sync: {synced_at}")
        print(f"  Contenu modifié: {'OUI' if content_changed else 'NON'}")
        if content_changed:
            print(f"  Ancien hash: {existing['content_hash']}")
            print(f"  Nouveau hash: {existing['new_hash']}")
        print(f"\n  Mode: {self.duplicate_mode}")
        print(f"\nOptions:")
        print(f"  [u] Update - Ré-envoyer")
        print(f"  [s] Skip   - Ignorer")
        print(f"  [a] Update All - Ré-envoyer tous les doublons")
        print(f"  [k] Skip All   - Ignorer tous les doublons")
        print(f"  [f] Force    - Forcer sans vérifier")

        while True:
            choice = input("\nAction [u/s/a/k/f]: ").strip().lower()
            if choice in ('u', 'update'): return 'update'
            elif choice in ('s', 'skip'): return 'skip'
            elif choice in ('a', 'update_all', 'all'): return 'update_all'
            elif choice in ('k', 'skip_all'): return 'skip_all'
            elif choice in ('f', 'force'): return 'force'
            else: print("Choix invalide: u, s, a, k, ou f")

    def resolve_duplicate_action(self, event: Dict[str, Any], existing: Dict[str, Any]) -> str:
        """Resolve action based on mode."""
        if self.duplicate_mode in ('skip', 'update', 'force'):
            return self.duplicate_mode

        if self.duplicate_mode == 'prompt':
            action = self.prompt_duplicate_action(event, existing)
            if action in ('update_all', 'skip_all'):
                self.duplicate_mode = 'update' if action == 'update_all' else 'skip'
                logger.info(f"Mode changé pour la session: {self.duplicate_mode}")
                return 'update' if action == 'update_all' else 'skip'
            return action

        return 'prompt'

    def log_sync_attempt(
        self,
        event: Dict[str, Any],
        org_unit_uid: str,
        target_system: str,
        request_payload: Dict[str, Any],
        status: str = 'pending'
    ) -> int:
        """Log a new sync attempt. Returns log ID."""
        content_hash = self.compute_content_hash(event)
        event_uid = event.get('event')

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                INSERT OR REPLACE INTO sync_log
                (event_uid, org_unit_uid, content_hash, status, target_system, request_payload)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (event_uid, org_unit_uid, content_hash, status, target_system, json.dumps(request_payload, ensure_ascii=False)))
            conn.commit()
            return cursor.lastrowid

    def update_sync_result(
        self,
        log_id: int,
        response_status: int,
        response_body: str = '',
        error_message: str = ''
    ):
        """Update sync log with target system response. Only mark 'synced' on 200 OK."""
        is_success = 200 <= response_status < 300
        status = 'synced' if is_success else 'failed'
        synced_at = datetime.now().isoformat() if is_success else None

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                UPDATE sync_log
                SET status = ?, response_status = ?, response_body = ?,
                    error_message = ?, synced_at = ?
                WHERE id = ?
            """, (status, response_status, response_body, error_message, synced_at, log_id))
            conn.commit()

        # Check rotation after each sync to handle large sync batches
        self._check_rotation()

        if is_success:
            logger.info(f"Sync confirmed for log {log_id}: HTTP {response_status}")
        else:
            logger.error(f"Sync failed for log {log_id}: HTTP {response_status} - {response_body[:200]}")

    def get_sync_stats(self) -> Dict[str, int]:
        """Get synchronization statistics."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("SELECT status, COUNT(*) FROM sync_log GROUP BY status")
            return {row[0]: row[1] for row in cursor.fetchall()}


def create_sync_log_manager(config: Dict[str, Any]) -> SyncLogManager:
    """Factory function."""
    return SyncLogManager(config)