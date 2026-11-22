#!/usr/bin/env python3
"""
Verify that the DHIS2 'cec' attribute exists and is populated for organisation units.

Run this on the VPS where the mediator is deployed:
    python scripts/verify_cec_attribute.py

Required environment variables (or .env file):
    DHIS2_BASE_URL   - DHIS2 server base URL (e.g. http://165.211.23.6:5001)
    DHIS2_USER       - DHIS2 username (Basic Auth)
    DHIS2_PASS       - DHIS2 password (Basic Auth)
    DHIS2_PAT        - Alternative: Personal Access Token (Bearer)
    OPENHIM_DHIS2_CHANNEL - Optional OpenHIM channel path prefix
    CEC_ATTRIBUTE_CODE  - Code of the CEC attribute to verify (default: cec)

Output:
    - Whether the CEC attribute exists
    - Number of orgUnits with/without CEC values
    - Sample CEC values for validation
"""

import os
import sys
import json
import urllib.request
import urllib.error
from typing import Dict, List, Optional, Tuple


def load_env() -> Dict[str, str]:
    """Load configuration from environment variables."""
    return {
        'dhis2_base_url': os.getenv('DHIS2_BASE_URL', '').rstrip('/'),
        'dhis2_user': os.getenv('DHIS2_USER', ''),
        'dhis2_pass': os.getenv('DHIS2_PASS', ''),
        'dhis2_pat': os.getenv('DHIS2_PAT', ''),
        'openhim_dhis2_channel': os.getenv('OPENHIM_DHIS2_CHANNEL', ''),
        'cec_attribute_code': os.getenv('CEC_ATTRIBUTE_CODE', 'cec'),
    }


def build_url(config: Dict[str, str], path: str) -> str:
    """Build a full DHIS2 API URL, optionally prefixed by OpenHIM channel."""
    base = config['dhis2_base_url']
    channel = config['openhim_dhis2_channel']
    if channel and not base.rstrip('/').endswith(channel.strip('/')):
        base = base + '/' + channel.strip('/')
    return base + path


def fetch_json(url: str, config: Dict[str, str]) -> Optional[dict]:
    """Fetch JSON from a DHIS2 API endpoint with Basic Auth or PAT."""
    req = urllib.request.Request(url)

    # Add authentication headers
    if config['dhis2_pat']:
        req.add_header('Authorization', f'Bearer {config["dhis2_pat"]}')
    elif config['dhis2_user'] and config['dhis2_pass']:
        import base64
        credentials = base64.b64encode(
            f'{config["dhis2_user"]}:{config["dhis2_pass"]}'.encode()
        ).decode()
        req.add_header('Authorization', f'Basic {credentials}')

    req.add_header('Accept', 'application/json')

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        print(f'ERROR: HTTP {e.code} for {url}')
        if e.code == 401:
            print('  Authentication failed — check DHIS2_USER/DHIS2_PASS or DHIS2_PAT')
        elif e.code == 403:
            print('  Forbidden — user may lack read access to organisation units')
        return None
    except urllib.error.URLError as e:
        print(f'ERROR: Could not reach {url}: {e.reason}')
        return None
    except Exception as e:
        print(f'ERROR: Unexpected error fetching {url}: {e}')
        return None


def find_attribute_by_code(config: Dict[str, str], code: str) -> Optional[dict]:
    """Search for a DHIS2 attribute by its code."""
    url = build_url(
        config,
        f'/api/attributes.json?filter=code:eq:{code}&fields=id,name,code,valueType,optionSet'
    )
    data = fetch_json(url, config)
    if data and data.get('attributes'):
        return data['attributes'][0]
    return None


def fetch_orgunits_with_attribute(
    config: Dict[str, str],
    attr_id: str,
    limit: int = 100
) -> Tuple[List[dict], int]:
    """Fetch organisation units with their CEC attribute value."""
    url = build_url(
        config,
        f'/api/organisationUnits.json?'
        f'fields=id,name,attributeValues[attribute,id,value]&'
        f'paging=false&pageSize={limit}'
    )
    data = fetch_json(url, config)
    if not data or 'organisationUnits' not in data:
        return [], 0

    org_units = data['organisationUnits']
    total = data.get('pager', {}).get('total', len(org_units))

    # Filter to only orgUnits that have the CEC attribute value
    with_cec = []
    without_cec = []

    for ou in org_units:
        attr_values = ou.get('attributeValues', [])
        cec_value = None
        for av in attr_values:
            if av.get('attribute', {}).get('id') == attr_id:
                cec_value = av.get('value')
                break

        entry = {'id': ou['id'], 'name': ou.get('name', ''), 'cec': cec_value}
        if cec_value:
            with_cec.append(entry)
        else:
            without_cec.append(entry)

    return with_cec + without_cec, total


def main():
    config = load_env()

    # Validate required config
    if not config['dhis2_base_url']:
        print('ERROR: DHIS2_BASE_URL is required')
        sys.exit(1)

    has_pat = bool(config['dhis2_pat'])
    has_basic = bool(config['dhis2_user'] and config['dhis2_pass'])
    if not has_pat and not has_basic:
        print('ERROR: DHIS2 credentials required — provide DHIS2_PAT or DHIS2_USER+DHIS2_PASS')
        sys.exit(1)

    code = config['cec_attribute_code']
    print(f'=== Verifying DHIS2 attribute "{code}" ===')
    print(f'  Base URL: {config["dhis2_base_url"]}')
    if config['openhim_dhis2_channel']:
        print(f'  OpenHIM Channel: {config["openhim_dhis2_channel"]}')
    print()

    # Step 1: Find the attribute by code
    print(f'Step 1: Searching for attribute with code "{code}"...')
    attr = find_attribute_by_code(config, code)

    if not attr:
        print(f'  RESULT: Attribute "{code}" NOT FOUND in DHIS2')
        print()
        print('RECOMMENDATION:')
        print(f'  - Create a DHIS2 organisation unit attribute with code "{code}"')
        print(f'  - Or set CEC_ATTRIBUTE_CODE to an existing attribute code')
        print(f'  - Or set TRANSFORM_CEC=false to skip CEC transformation')
        sys.exit(1)

    attr_id = attr['id']
    print(f'  RESULT: Attribute found!')
    print(f'    ID: {attr_id}')
    print(f'    Name: {attr.get("name", "N/A")}')
    print(f'    Code: {attr.get("code", "N/A")}')
    print(f'    Value Type: {attr.get("valueType", "N/A")}')
    if attr.get('optionSet'):
        print(f'    Option Set: {attr["optionSet"].get("id", "N/A")}')
    print()

    # Step 2: Fetch organisation units with the attribute value
    print(f'Step 2: Fetching organisation units and their "{code}" values...')
    org_units, total_count = fetch_orgunits_with_attribute(config, attr_id)

    if not org_units:
        print('  RESULT: No organisation units found')
        print()
        print('RECOMMENDATION:')
        print('  - Check that the DHIS2 user has read access to organisation units')
        print('  - Verify DHIS2_BASE_URL and OPENHIM_DHIS2_CHANNEL are correct')
        sys.exit(1)

    with_cec = [ou for ou in org_units if ou['cec']]
    without_cec = [ou for ou in org_units if not ou['cec']]

    print(f'  Total orgUnits fetched: {len(org_units)} (reported total: {total_count})')
    print(f'  With "{code}" value: {len(with_cec)}')
    print(f'  Without "{code}" value: {len(without_cec)}')
    print()

    # Step 3: Show sample values
    if with_cec:
        print(f'Step 3: Sample "{code}" values:')
        for ou in with_cec[:5]:
            print(f'    {ou["name"]} ({ou["id"]}): cec={ou["cec"]}')
        if len(with_cec) > 5:
            print(f'    ... and {len(with_cec) - 5} more')
        print()

    if without_cec:
        print(f'WARNING: {len(without_cec)} orgUnits are missing "{code}" values:')
        for ou in without_cec[:5]:
            print(f'    {ou["name"]} ({ou["id"]}): cec=<missing>')
        if len(without_cec) > 5:
            print(f'    ... and {len(without_cec) - 5} more')
        print()

    # Step 4: Recommendation
    print('=== Recommendation ===')
    if not with_cec:
        print('CRITICAL: No orgUnits have CEC values. CEC transformation will produce')
        print('  null values for all events. Consider:')
        print('  1. Populate the CEC attribute in DHIS2 for all orgUnits')
        print('  2. Set TRANSFORM_CEC=false to skip CEC transformation')
        print('  3. Use a fallback mapping (CSV) for CEC values')
    elif len(without_cec) > len(with_cec) * 0.1:
        print(f'WARNING: {len(without_cec)} orgUnits ({len(without_cec)/len(org_units)*100:.1f}%)')
        print('  are missing CEC values. Events for these orgUnits will have')
        print('  null CEC unless a fallback strategy is used.')
        print()
        print('  Consider setting TRANSFORM_CEC=true with a fallback CSV mapping')
        print('  for orgUnits without CEC values.')
    else:
        print(f'OK: {len(with_cec)} orgUnits ({len(with_cec)/len(org_units)*100:.1f}%)')
        print('  have CEC values. CEC transformation should work for most events.')


if __name__ == '__main__':
    main()