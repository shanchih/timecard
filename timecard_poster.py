import csv
import json
import requests
import os
import sys
import getpass
from datetime import datetime

def ensure_tmp_directory():
    """
    Ensure the ./tmp directory exists in current working directory for storing JSON payloads
    """
    tmp_dir = './tmp'
    if not os.path.exists(tmp_dir):
        os.makedirs(tmp_dir)
        print(f"Created directory: {tmp_dir}")
    return tmp_dir

def convert_csv_to_json_payloads(csv_file_path):
    """
    Convert CSV timecard data to JSON payloads in the required Oracle format
    """
    json_payloads = []
    
    with open(csv_file_path, 'r', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        
        for row in reader:
            # Convert date format from "29-Sep-25" to "2025-09-29"
            try:
                reporting_date = datetime.strptime(row['Time Reporting Date'], '%d-%b-%y')
                formatted_date = reporting_date.strftime('%Y-%m-%d')
            except ValueError:
                print(f"Warning: Invalid date format for row: {row}")
                continue
            
            # Create JSON payload for each record
            payload = {
                "processInline": "N",
                "processMode": "TIME_SUBMIT",
                "timeRecordEvent": [
                    {
                        "startTime": f"{formatted_date}T00:00:00.000-08:00",
                        "stopTime": "",
                        "measure": row['Duration'],
                        "reporterIdType": "PERSON",
                        "reporterId": row['Employee No'],
                        "comment": row['Comment'] or "",  # Handle empty comments
                        "operationType": "ADD",
                        "referenceDate": formatted_date,
                        "timeRecordEventAttribute": [
                            {
                                "attributeName": "PayrollTimeType",
                                "attributeValue": row['Time Reporting Code']
                            }
                        ]
                    }
                ]
            }
            
            json_payloads.append(payload)
    
    return json_payloads

def save_payloads_to_tmp(json_payloads, base_filename="timecard_payload"):
    """
    Save JSON payloads to ./tmp directory with timestamp
    """
    tmp_dir = ensure_tmp_directory()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Save individual payload files
    individual_files = []
    for i, payload in enumerate(json_payloads):
        filename = f"{base_filename}_{timestamp}_{i:03d}.json"
        filepath = os.path.join(tmp_dir, filename)
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        
        individual_files.append(filepath)
        print(f"Saved payload to: {filepath}")
    
    # Save combined payload file
    combined_filename = f"{base_filename}_combined_{timestamp}.json"
    combined_filepath = os.path.join(tmp_dir, combined_filename)
    
    with open(combined_filepath, 'w', encoding='utf-8') as f:
        json.dump(json_payloads, f, indent=2, ensure_ascii=False)
    
    print(f"Saved combined payloads to: {combined_filepath}")
    
    return individual_files, combined_filepath

def get_api_endpoint(base_url):
    """
    Construct the full API endpoint from base URL
    """
    # Remove trailing slash if present
    base_url = base_url.rstrip('/')
    # Add the specific endpoint path
    endpoint = f"{base_url}/hcmRestApi/resources/11.13.18.05/timeRecordEventRequests/"
    return endpoint

def post_to_oracle(json_payload, api_endpoint, auth):
    """
    Post a single JSON payload to Oracle endpoint
    """
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json'
    }
    
    try:
        response = requests.post(
            api_endpoint,
            json=json_payload,
            headers=headers,
            auth=auth,
            timeout=30
        )
        
        response.raise_for_status()
        print(f"✓ Successfully posted record for employee {json_payload['timeRecordEvent'][0]['reporterId']}")
        return response.json()
        
    except requests.exceptions.RequestException as e:
        print(f"✗ Error posting record for employee {json_payload['timeRecordEvent'][0]['reporterId']}: {e}")
        if hasattr(e, 'response') and e.response is not None:
            print(f"  Response status: {e.response.status_code}")
            print(f"  Response body: {e.response.text}")
        return None

def load_and_post_from_tmp(filepath, api_endpoint, auth):
    """
    Load a JSON payload from ./tmp directory and post to Oracle
    """
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            payload = json.load(f)
        
        return post_to_oracle(payload, api_endpoint, auth)
    except Exception as e:
        print(f"Error loading payload from {filepath}: {e}")
        return None

def get_input_parameters():
    """
    Get input parameters from command line arguments or prompt user
    """
    if len(sys.argv) >= 6:
        # Get parameters from command line arguments
        base_url = sys.argv[1]
        username = sys.argv[2]
        password = sys.argv[3]
        post_to_oracle_flag = sys.argv[4].upper()
        csv_file_path = sys.argv[5]
        
        # Remove single quotes from password if present
        if password.startswith("'") and password.endswith("'"):
            password = password[1:-1]
        
    else:
        # Interactive input
        print("Please provide the required parameters:")
        base_url = input("Base URL (e.g., https://hckz-dev5.fa.ocs.oraclecloud.com): ").strip()
        username = input("Username: ").strip()
        password = getpass.getpass("Password: ")
        post_to_oracle_flag = input("Post to Oracle? (Y/N): ").strip().upper()
        csv_file_path = input("Timecard CSV file path: ").strip()
    
    # Validate post_to_oracle_flag
    if post_to_oracle_flag not in ['Y', 'N']:
        print("Warning: Invalid value for post flag. Using default 'N'")
        post_to_oracle_flag = 'N'
    
    # Set default CSV file if not provided
    if not csv_file_path:
        csv_file_path = 'timecard.csv'
        print(f"Using default CSV file: {csv_file_path}")
    
    return base_url, username, password, post_to_oracle_flag, csv_file_path

def main():
    try:
        # Get input parameters
        base_url, username, password, post_to_oracle_flag, csv_file_path = get_input_parameters()
        
        # Validate inputs
        if not base_url:
            print("Error: Base URL is required")
            sys.exit(1)
        if not username:
            print("Error: Username is required")
            sys.exit(1)
        if not password:
            print("Error: Password is required")
            sys.exit(1)
        if not csv_file_path:
            print("Error: CSV file path is required")
            sys.exit(1)
        
        # Check if CSV file exists
        if not os.path.exists(csv_file_path):
            print(f"Error: CSV file '{csv_file_path}' not found")
            sys.exit(1)
        
        # Construct API endpoint (even if not posting, for information)
        api_endpoint = get_api_endpoint(base_url)
        auth = (username, password)
        
        print(f"Timecard CSV file: {csv_file_path}")
        print(f"Using API endpoint: {api_endpoint}")
        print(f"Username: {username}")
        print(f"Post to Oracle: {post_to_oracle_flag}")
        
        # Convert CSV to JSON payloads
        print("\nConverting CSV to JSON payloads...")
        json_payloads = convert_csv_to_json_payloads(csv_file_path)
        
        print(f"Converted {len(json_payloads)} records to JSON payloads")
        
        # Save payloads to ./tmp directory
        print("Saving payloads to ./tmp directory...")
        individual_files, combined_file = save_payloads_to_tmp(json_payloads)
        
        # Post to Oracle only if flag is 'Y'
        if post_to_oracle_flag == 'Y':
            print("\nPosting records to Oracle...")
            successful_posts = 0
            
            for i, payload in enumerate(json_payloads):
                print(f"Posting record {i+1}/{len(json_payloads)}...")
                result = post_to_oracle(payload, api_endpoint, auth)
                if result is not None:
                    successful_posts += 1
            
            print(f"\nSummary: Successfully posted {successful_posts} out of {len(json_payloads)} records")
        else:
            print("\nSkipping Oracle posting as requested (Post flag = 'N')")
            print(f"Generated {len(json_payloads)} JSON payloads without posting")
        
        print(f"\nPayload files saved in: ./tmp/")
        print(f"Individual files: {len(individual_files)}")
        print(f"Combined file: {combined_file}")
        
    except FileNotFoundError:
        print(f"Error: CSV file '{csv_file_path}' not found")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nOperation cancelled by user")
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}")
        sys.exit(1)

def post_from_tmp_directory(base_url, username, password, pattern="timecard_payload_*.json"):
    """
    Function to post previously saved payloads from ./tmp directory
    Useful for retrying failed posts or processing saved files
    """
    import glob
    
    tmp_dir = './tmp'
    file_pattern = os.path.join(tmp_dir, pattern)
    payload_files = glob.glob(file_pattern)
    
    # Filter out combined files and only use individual payload files
    individual_files = [f for f in payload_files if "combined" not in f]
    
    print(f"Found {len(individual_files)} payload files in ./tmp")
    
    # Construct API endpoint and auth
    api_endpoint = get_api_endpoint(base_url)
    auth = (username, password)
    
    successful_posts = 0
    for filepath in individual_files:
        result = load_and_post_from_tmp(filepath, api_endpoint, auth)
        if result is not None:
            successful_posts += 1
    
    print(f"Successfully posted {successful_posts} out of {len(individual_files)} records from ./tmp")
    return successful_posts

if __name__ == "__main__":
    # Display usage instructions
    if len(sys.argv) > 1 and sys.argv[1] in ['-h', '--help']:
        print("""
Usage: python timecard_poster.py [base_url] [username] [password] [post_flag] [csv_file]
        
Arguments:
  base_url   - Oracle base URL (e.g., https://hckz-dev5.fa.ocs.oraclecloud.com)
  username   - Your username for authentication
  password   - Your password (enclose in single quotes if it contains special characters)
  post_flag  - Whether to post to Oracle: 'Y' to post, 'N' to generate JSON only
  csv_file   - Path to the timecard CSV file
        
Examples:
  # Generate JSON payloads and post to Oracle
  python timecard_poster.py https://hckz-dev5.fa.ocs.oraclecloud.com my_username 'my_password' Y timecard.csv
  
  # Generate JSON payloads without posting to Oracle
  python timecard_poster.py https://hckz-dev5.fa.ocs.oraclecloud.com my_username 'my_password' N timecard.csv
  
  # Use different CSV file
  python timecard_poster.py https://hckz-dev5.fa.ocs.oraclecloud.com my_username 'my_password' Y /path/to/my_timecard.csv
  
  # Interactive mode - will prompt for all inputs
  python timecard_poster.py
        """)
        sys.exit(0)
    
    main()