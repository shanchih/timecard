import csv
import json
import requests
import os
import sys
import getpass
import time
import logging
import threading
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

# Add these constants at the top of the file after imports
DEFAULT_MAX_WORKERS = 10  # Default number of threads
DEFAULT_BATCH_SIZE = 50   # Default batch size for processing
REQUEST_TIMEOUT = 30      # Timeout for API requests
RETRY_ATTEMPTS = 3        # Number of retry attempts for failed requests
RETRY_DELAY = 2           # Delay between retries in seconds

def setup_logging(log_dir='./logs'):
    """
    Set up logging to both console and file with proper encoding for Windows
    """
    # Create logs directory if it doesn't exist
    if not os.path.exists(log_dir):
        os.makedirs(log_dir)
    
    # Create logger
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    
    # Clear any existing handlers
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
    
    # Create formatter - use ASCII-only characters for compatibility
    formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    
    # Console handler with UTF-8 encoding for Windows compatibility
    try:
        # Try to set up UTF-8 console handler
        if sys.platform == "win32":
            # On Windows, use a handler that handles encoding properly
            console_handler = logging.StreamHandler(sys.stdout)
            # Force UTF-8 encoding for the console handler
            import io
            if hasattr(sys.stdout, 'reconfigure'):
                sys.stdout.reconfigure(encoding='utf-8')
        else:
            console_handler = logging.StreamHandler(sys.stdout)
    except:
        console_handler = logging.StreamHandler(sys.stdout)
    
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    
    # Main log file handler with UTF-8 encoding
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    main_log_file = os.path.join(log_dir, f'timecard_poster_{timestamp}.log')
    file_handler = logging.FileHandler(main_log_file, encoding='utf-8')
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    
    # Error log file handler (only warnings and errors) with UTF-8 encoding
    error_log_file = os.path.join(log_dir, f'timecard_errors_{timestamp}.log')
    error_handler = logging.FileHandler(error_log_file, encoding='utf-8')
    error_handler.setLevel(logging.WARNING)
    error_handler.setFormatter(formatter)
    logger.addHandler(error_handler)
    
    # Project/Task lookup failures log file with UTF-8 encoding
    lookup_log_file = os.path.join(log_dir, f'project_task_lookup_failures_{timestamp}.log')
    lookup_handler = logging.FileHandler(lookup_log_file, encoding='utf-8')
    lookup_handler.setLevel(logging.WARNING)
    lookup_handler.setFormatter(formatter)
    logger.addHandler(lookup_handler)
    
    logging.info(f"Logging initialized. Main log: {main_log_file}")
    logging.info(f"Error log: {error_log_file}")
    logging.info(f"Lookup failures log: {lookup_log_file}")
    
    return main_log_file, error_log_file, lookup_log_file

def ensure_tmp_directory():
    """
    Ensure the ./tmp directory exists in current working directory for storing JSON payloads
    """
    tmp_dir = './tmp'
    if not os.path.exists(tmp_dir):
        os.makedirs(tmp_dir)
        logging.info(f"Created directory: {tmp_dir}")
    return tmp_dir

def get_project_id(base_url, auth, project_name):
    """
    Query ProjectId by ProjectName using REST API
    """
    try:
        # URL encode the project name for the query
        import urllib.parse
        encoded_project_name = urllib.parse.quote(project_name)
        
        project_url = f"{base_url.rstrip('/')}/fscmRestApi/resources/latest/projects?q=ProjectName={encoded_project_name}"
        
        response = requests.get(
            project_url,
            auth=auth,
            headers={'Accept': 'application/json'},
            timeout=30
        )
        
        response.raise_for_status()
        data = response.json()
        
        if 'items' in data and len(data['items']) > 0:
            project_id = data['items'][0]['ProjectId']
            logging.info(f"Found ProjectId '{project_id}' for ProjectName '{project_name}'")
            return project_id
        else:
            logging.warning(f"No project found for ProjectName '{project_name}'")
            return None
            
    except requests.exceptions.RequestException as e:
        logging.error(f"Error querying project '{project_name}': {e}")
        return None

def get_task_id(base_url, auth, project_id, task_number):
    """
    Query TaskId by ProjectId and TaskNumber using REST API
    """
    try:
        task_url = f"{base_url.rstrip('/')}/fscmRestApi/resources/latest/projects/{project_id}/child/Tasks?q=TaskNumber={task_number}"
        
        response = requests.get(
            task_url,
            auth=auth,
            headers={'Accept': 'application/json'},
            timeout=30
        )
        
        response.raise_for_status()
        data = response.json()
        
        if 'items' in data and len(data['items']) > 0:
            task_id = data['items'][0]['TaskId']
            logging.info(f"Found TaskId '{task_id}' for ProjectId '{project_id}', TaskNumber '{task_number}'")
            return task_id
        else:
            logging.warning(f"No task found for ProjectId '{project_id}', TaskNumber '{task_number}'")
            return None
            
    except requests.exceptions.RequestException as e:
        logging.error(f"Error querying task for ProjectId '{project_id}', TaskNumber '{task_number}': {e}")
        return None

def convert_csv_to_json_payloads(csv_file_path, base_url, auth, max_workers=None):
    """
    Convert CSV timecard data to JSON payloads in the required Oracle format
    """
    if max_workers is None:
        max_workers = DEFAULT_MAX_WORKERS
    
    json_payloads = []
    project_cache = {}  # Cache for project name to ID mappings
    task_cache = {}     # Cache for project_id+task_number to task_id mappings
    lookup_failures = []  # Track records with lookup failures
    
    # Thread-safe caches and failure tracking
    cache_lock = threading.Lock()
    failures_lock = threading.Lock()
    payloads_lock = threading.Lock()
    
    def process_row(row_num, row):
        nonlocal json_payloads, project_cache, task_cache, lookup_failures
        
        logging.info(f"Processing row {row_num}: Employee {row['Employee No']}, Date {row['Time Reporting Date']}")
        
        # Convert date format from "8/18/2025" (MM/DD/YYYY) to "2025-08-18"
        try:
            reporting_date = datetime.strptime(row['Time Reporting Date'], '%m/%d/%Y')
            formatted_date = reporting_date.strftime('%Y-%m-%d')
        except ValueError as e:
            logging.warning(f"Invalid date format for row {row_num}: {row['Time Reporting Date']}. Error: {e}")
            return None
        
        # Create base payload
        payload = {
            "processInline": "Y",
            "processMode": "TIME_SUBMIT",
            "timeRecordEvent": [
                {
                    "startTime": f"{formatted_date}T00:00:00.000-08:00",
                    "stopTime": "",
                    "measure": row['Duration'],
                    "reporterIdType": "PERSON",
                    "reporterId": row['Employee No'],
                    "comment": row.get('COMMENT', '') or row.get('Comment', '') or "",  # Handle both COMMENT and Comment columns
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
        
        # Add Project and Task attributes if available
        project_name = row.get('Project Name', '') or row.get('Project Nmae', '')  # Handle both spellings
        project_name = project_name.strip()
        task_number = row.get('Task', '').strip()
        system_linkage_function = row.get('PJC_SYSTEM_LINKAGE_FUNCTION', '').strip()
        expenditure_type_id = row.get('PJC_EXPENDITURE_TYPE_ID', '').strip()
        expenditure_type_name = row.get('PJC_EXPENDITURE_TYPE_NAME', '').strip()
        
        lookup_issue = None
        
        if project_name and task_number:
            logging.info(f"  Looking up project/task: '{project_name}' / '{task_number}'")
            
            # Get ProjectId with thread-safe cache access
            with cache_lock:
                if project_name not in project_cache:
                    project_id = get_project_id(base_url, auth, project_name)
                    project_cache[project_name] = project_id
                else:
                    project_id = project_cache[project_name]
            
            # Get TaskId if ProjectId was found
            if project_id:
                cache_key = f"{project_id}_{task_number}"
                with cache_lock:
                    if cache_key not in task_cache:
                        task_id = get_task_id(base_url, auth, project_id, task_number)
                        task_cache[cache_key] = task_id
                    else:
                        task_id = task_cache[cache_key]
                
                # Add project and task attributes to payload
                if task_id:
                    # Add required project attributes
                    project_attributes = [
                        {
                            "attributeName": "PJC_PROJECT_ID",
                            "attributeValue": project_id
                        },
                        {
                            "attributeName": "PJC_TASK_ID", 
                            "attributeValue": task_id
                        }
                    ]
                    
                    # Add additional project attributes if available
                    if system_linkage_function:
                        project_attributes.append({
                            "attributeName": "PJC_SYSTEM_LINKAGE_FUNCTION",
                            "attributeValue": system_linkage_function
                        })
                    
                    if expenditure_type_id:
                        project_attributes.append({
                            "attributeName": "PJC_EXPENDITURE_TYPE_ID",
                            "attributeValue": expenditure_type_id
                        })
                    
                    if expenditure_type_name:
                        project_attributes.append({
                            "attributeName": "PJC_EXPENDITURE_TYPE_NAME",
                            "attributeValue": expenditure_type_name
                        })
                    
                    # Add all project attributes to payload
                    payload['timeRecordEvent'][0]['timeRecordEventAttribute'].extend(project_attributes)
                    logging.info(f"  Added project/task attributes: {project_id} / {task_id}")
                    
                    # Log warning if required project attributes are missing
                    if not system_linkage_function:
                        logging.warning(f"  Missing PJC_SYSTEM_LINKAGE_FUNCTION for project '{project_name}', task '{task_number}'")
                    if not expenditure_type_id:
                        logging.warning(f"  Missing PJC_EXPENDITURE_TYPE_ID for project '{project_name}', task '{task_number}'")
                    if not expenditure_type_name:
                        logging.warning(f"  Missing PJC_EXPENDITURE_TYPE_NAME for project '{project_name}', task '{task_number}'")
                        
                else:
                    lookup_issue = f"Could not find TaskId for Project '{project_name}', Task '{task_number}'"
                    logging.warning(f"  {lookup_issue}")
            else:
                lookup_issue = f"Could not find ProjectId for Project '{project_name}'"
                logging.warning(f"  {lookup_issue}")
        elif project_name or task_number:
            lookup_issue = f"Incomplete project/task information - Project: '{project_name}', Task: '{task_number}'"
            logging.warning(f"  {lookup_issue}")
        
        # Record lookup failures for troubleshooting
        if lookup_issue:
            with failures_lock:
                lookup_failures.append({
                    'row_number': row_num,
                    'employee_no': row['Employee No'],
                    'date': row['Time Reporting Date'],
                    'project_name': project_name,
                    'task_number': task_number,
                    'issue': lookup_issue
                })
        
        return payload
    
    # Read CSV and process rows in parallel
    with open(csv_file_path, 'r', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        rows = list(enumerate(reader, 1))
    
    logging.info(f"Processing {len(rows)} rows with {max_workers} workers...")
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        future_to_row = {executor.submit(process_row, row_num, row): (row_num, row) for row_num, row in rows}
        
        # Collect results as they complete
        for future in as_completed(future_to_row):
            row_num, row = future_to_row[future]
            try:
                payload = future.result()
                if payload:
                    with payloads_lock:
                        json_payloads.append(payload)
            except Exception as exc:
                logging.error(f"Row {row_num} generated an exception: {exc}")
                with failures_lock:
                    lookup_failures.append({
                        'row_number': row_num,
                        'employee_no': row['Employee No'],
                        'date': row['Time Reporting Date'],
                        'project_name': '',
                        'task_number': '',
                        'issue': f"Processing exception: {exc}"
                    })
    
    # Log summary of lookup failures
    if lookup_failures:
        logging.warning(f"Project/Task lookup failures: {len(lookup_failures)} records")
        for failure in lookup_failures[:10]:  # Show first 10 failures
            logging.warning(f"  Row {failure['row_number']}: Employee {failure['employee_no']}, Date {failure['date']} - {failure['issue']}")
        if len(lookup_failures) > 10:
            logging.warning(f"  ... and {len(lookup_failures) - 10} more failures")
    else:
        logging.info("All project/task lookups completed successfully")
    
    return json_payloads, lookup_failures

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
    
    # Save combined payload file
    combined_filename = f"{base_filename}_combined_{timestamp}.json"
    combined_filepath = os.path.join(tmp_dir, combined_filename)
    
    with open(combined_filepath, 'w', encoding='utf-8') as f:
        json.dump(json_payloads, f, indent=2, ensure_ascii=False)
    
    logging.info(f"Saved {len(individual_files)} individual payloads and 1 combined payload to ./tmp/")
    
    return individual_files, combined_filepath

def save_lookup_failures_to_csv(lookup_failures, csv_file_path):
    """
    Save project/task lookup failures to a CSV file for troubleshooting
    """
    if not lookup_failures:
        return None
    
    logs_dir = './logs'
    if not os.path.exists(logs_dir):
        os.makedirs(logs_dir)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    failures_file = os.path.join(logs_dir, f'lookup_failures_{timestamp}.csv')
    
    with open(failures_file, 'w', newline='', encoding='utf-8') as f:
        fieldnames = ['row_number', 'employee_no', 'date', 'project_name', 'task_number', 'issue']
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(lookup_failures)
    
    logging.info(f"Saved {len(lookup_failures)} lookup failures to: {failures_file}")
    return failures_file

def get_api_endpoint(base_url):
    """
    Construct the full API endpoint from base URL
    """
    # Remove trailing slash if present
    base_url = base_url.rstrip('/')
    # Add the specific endpoint path
    endpoint = f"{base_url}/hcmRestApi/resources/11.13.18.05/timeRecordEventRequests/"
    return endpoint

def post_single_record(record_data):
    """
    Post a single record to Oracle with retry logic
    """
    api_endpoint, auth, payload, index, total = record_data
    
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json'
    }
    
    employee_id = payload['timeRecordEvent'][0]['reporterId']
    date = payload['timeRecordEvent'][0]['referenceDate']
    
    for attempt in range(RETRY_ATTEMPTS):
        try:
            response = requests.post(
                api_endpoint,
                json=payload,
                headers=headers,
                auth=auth,
                timeout=REQUEST_TIMEOUT
            )
            
            response.raise_for_status()
            
            # Use ASCII characters instead of Unicode to avoid encoding issues
            logging.info(f"  [SUCCESS] Posted record {index+1}/{total} - Employee {employee_id}")
            return {
                'status': 'success',
                'index': index,
                'employee_no': employee_id,
                'date': date
            }
            
        except requests.exceptions.RequestException as e:
            if attempt < RETRY_ATTEMPTS - 1:
                logging.warning(f"  [RETRY] Attempt {attempt + 1} failed for record {index+1}/{total} - Employee {employee_id}. Retrying in {RETRY_DELAY}s...")
                time.sleep(RETRY_DELAY)
            else:
                logging.error(f"  [FAILED] Record {index+1}/{total} - Employee {employee_id}: {e}")
                
                error_details = {
                    'status': 'failed',
                    'index': index,
                    'employee_no': employee_id,
                    'date': date,
                    'error': str(e)
                }
                
                if hasattr(e, 'response') and e.response is not None:
                    error_details['status_code'] = e.response.status_code
                    error_details['response_text'] = e.response.text
                    logging.error(f"  Response status: {e.response.status_code}")
                    # Limit response text length to avoid huge log files
                    response_preview = e.response.text[:500] + "..." if len(e.response.text) > 500 else e.response.text
                    logging.error(f"  Response preview: {response_preview}")
                
                return error_details
    
    # This should not be reached, but just in case
    return {
        'status': 'failed',
        'index': index,
        'employee_no': employee_id,
        'date': date,
        'error': 'All retry attempts exhausted'
    }

def post_to_oracle_parallel(json_payloads, api_endpoint, auth, max_workers=None):
    """
    Post JSON payloads to Oracle endpoint using multiple threads
    """
    if max_workers is None:
        max_workers = DEFAULT_MAX_WORKERS
    
    total_records = len(json_payloads)
    successful_posts = 0
    failed_records = []
    
    logging.info(f"Posting {total_records} records to Oracle using {max_workers} threads...")
    
    # Prepare data for workers
    record_data_list = [
        (api_endpoint, auth, payload, i, total_records) 
        for i, payload in enumerate(json_payloads)
    ]
    
    start_time = time.time()
    
    # Use ThreadPoolExecutor for parallel posting
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        future_to_record = {
            executor.submit(post_single_record, record_data): record_data 
            for record_data in record_data_list
        }
        
        # Process completed tasks
        completed_count = 0
        for future in as_completed(future_to_record):
            completed_count += 1
            result = future.result()
            if result['status'] == 'success':
                successful_posts += 1
            else:
                failed_records.append(result)
            
            # Progress update every 100 records
            if completed_count % 100 == 0:
                progress_percent = (completed_count / total_records) * 100
                logging.info(f"Progress: {completed_count}/{total_records} ({progress_percent:.1f}%) - Success: {successful_posts}, Failed: {len(failed_records)}")
    
    end_time = time.time()
    total_time = end_time - start_time
    
    logging.info(f"Parallel posting completed in {total_time:.2f} seconds")
    logging.info(f"Records per second: {total_records / total_time:.2f}")
    
    # Save failed records to file
    if failed_records:
        save_failed_records_to_csv(failed_records, json_payloads)
    
    return successful_posts, failed_records

def save_failed_records_to_csv(failed_records, json_payloads=None):
    """
    Save failed posting records to a CSV file for troubleshooting
    """
    logs_dir = './logs'
    if not os.path.exists(logs_dir):
        os.makedirs(logs_dir)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    failures_file = os.path.join(logs_dir, f'posting_failures_{timestamp}.csv')
    
    with open(failures_file, 'w', newline='', encoding='utf-8') as f:
        fieldnames = ['record_index', 'employee_no', 'date', 'time_reporting_code', 'duration', 'error', 'status_code', 'response_text']
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        
        for record in failed_records:
            # Extract time reporting code and duration from the original payload if available
            time_reporting_code = ''
            duration = ''
            
            if json_payloads and record['index'] < len(json_payloads):
                try:
                    payload = json_payloads[record['index']]
                    time_record_event = payload.get('timeRecordEvent', [{}])[0]
                    time_reporting_code = ''
                    duration = time_record_event.get('measure', '')
                    
                    # Extract time reporting code from attributes
                    attributes = time_record_event.get('timeRecordEventAttribute', [])
                    for attr in attributes:
                        if attr.get('attributeName') == 'PayrollTimeType':
                            time_reporting_code = attr.get('attributeValue', '')
                            break
                except (IndexError, KeyError, TypeError):
                    # If we can't extract the data, leave fields blank
                    pass
            
            writer.writerow({
                'record_index': record['index'],
                'employee_no': record['employee_no'],
                'date': record['date'],
                'time_reporting_code': time_reporting_code,
                'duration': duration,
                'error': record.get('error', ''),
                'status_code': record.get('status_code', ''),
                'response_text': record.get('response_text', '')[:500]  # Limit response text length
            })
    
    logging.warning(f"Saved {len(failed_records)} posting failures to: {failures_file}")
    return failures_file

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
        
        # Check for optional thread count parameter
        max_workers = DEFAULT_MAX_WORKERS
        if len(sys.argv) >= 7:
            try:
                max_workers = int(sys.argv[6])
                logging.info(f"Using custom thread count: {max_workers}")
            except ValueError:
                logging.warning(f"Invalid thread count '{sys.argv[6]}', using default: {DEFAULT_MAX_WORKERS}")
        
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
        
        # Ask for thread count
        try:
            max_workers = int(input(f"Number of threads (default {DEFAULT_MAX_WORKERS}): ").strip() or DEFAULT_MAX_WORKERS)
        except ValueError:
            max_workers = DEFAULT_MAX_WORKERS
            logging.info(f"Using default thread count: {max_workers}")
    
    # Validate post_to_oracle_flag
    if post_to_oracle_flag not in ['Y', 'N']:
        logging.warning("Invalid value for post flag. Using default 'N'")
        post_to_oracle_flag = 'N'
    
    # Set default CSV file if not provided
    if not csv_file_path:
        csv_file_path = 'timecard.csv'
        logging.info(f"Using default CSV file: {csv_file_path}")
    
    return base_url, username, password, post_to_oracle_flag, csv_file_path, max_workers

def main():
    # Setup logging first
    main_log_file, error_log_file, lookup_log_file = setup_logging()
    
    try:
        # Get input parameters
        base_url, username, password, post_to_oracle_flag, csv_file_path, max_workers = get_input_parameters()
        
        # Validate inputs
        if not base_url:
            logging.error("Base URL is required")
            sys.exit(1)
        if not username:
            logging.error("Username is required")
            sys.exit(1)
        if not password:
            logging.error("Password is required")
            sys.exit(1)
        if not csv_file_path:
            logging.error("CSV file path is required")
            sys.exit(1)
        
        # Check if CSV file exists
        if not os.path.exists(csv_file_path):
            logging.error(f"CSV file '{csv_file_path}' not found")
            sys.exit(1)
        
        # Construct API endpoint and auth
        api_endpoint = get_api_endpoint(base_url)
        auth = (username, password)
        
        logging.info(f"Timecard CSV file: {csv_file_path}")
        logging.info(f"Using API endpoint: {api_endpoint}")
        logging.info(f"Username: {username}")
        logging.info(f"Post to Oracle: {post_to_oracle_flag}")
        logging.info(f"Max workers/threads: {max_workers}")
        
        # Convert CSV to JSON payloads with parallel processing
        logging.info("Converting CSV to JSON payloads...")
        json_payloads, lookup_failures = convert_csv_to_json_payloads(csv_file_path, base_url, auth, max_workers)
        
        logging.info(f"Converted {len(json_payloads)} records to JSON payloads")
        
        if len(json_payloads) == 0:
            logging.warning("No valid records to process. Exiting.")
            return
        
        # Save lookup failures to CSV for troubleshooting
        if lookup_failures:
            lookup_failures_file = save_lookup_failures_to_csv(lookup_failures, csv_file_path)
            logging.warning(f"Project/Task lookup failures saved to: {lookup_failures_file}")
        
        # Save payloads to ./tmp directory
        logging.info("Saving payloads to ./tmp directory...")
        individual_files, combined_file = save_payloads_to_tmp(json_payloads)
        
        # Post to Oracle only if flag is 'Y'
        if post_to_oracle_flag == 'Y':
            logging.info(f"Posting {len(json_payloads)} records to Oracle using {max_workers} threads...")
            successful_posts, failed_records = post_to_oracle_parallel(json_payloads, api_endpoint, auth, max_workers)
            
            logging.info(f"Summary: Successfully posted {successful_posts} out of {len(json_payloads)} records")
            if failed_records:
                logging.warning(f"Failed to post {len(failed_records)} records. Check posting failures CSV for details.")
        else:
            logging.info("Skipping Oracle posting as requested (Post flag = 'N')")
            logging.info(f"Generated {len(json_payloads)} JSON payloads without posting")
        
        logging.info(f"Payload files saved in: ./tmp/")
        logging.info(f"Individual files: {len(individual_files)}")
        logging.info(f"Combined file: {combined_file}")
        logging.info(f"Log files:")
        logging.info(f"  Main log: {main_log_file}")
        logging.info(f"  Error log: {error_log_file}")
        logging.info(f"  Lookup failures: {lookup_log_file}")
        
    except FileNotFoundError:
        logging.error(f"CSV file '{csv_file_path}' not found")
        sys.exit(1)
    except KeyboardInterrupt:
        logging.info("Operation cancelled by user")
        sys.exit(1)
    except Exception as e:
        logging.error(f"Unexpected error: {e}")
        import traceback
        logging.error(traceback.format_exc())
        sys.exit(1)

if __name__ == "__main__":
    # Display usage instructions
    if len(sys.argv) > 1 and sys.argv[1] in ['-h', '--help']:
        print("""
Usage: python timecard_poster.py [base_url] [username] [password] [post_flag] [csv_file] [threads]
        
Arguments:
  base_url    - Oracle base URL (e.g., https://hckz-dev5.fa.ocs.oraclecloud.com)
  username    - Your username for authentication
  password    - Your password (enclose in single quotes if it contains special characters)
  post_flag   - Whether to post to Oracle: 'Y' to post, 'N' to generate JSON only
  csv_file    - Path to the timecard CSV file
  threads     - Optional: Number of threads to use (default: 10)
        
Examples:
  # Generate JSON payloads and post to Oracle with 20 threads
  python timecard_poster.py https://hckz-dev5.fa.ocs.oraclecloud.com my_username 'my_password' Y timecard.csv 20
  
  # Generate JSON payloads and post to Oracle with default threads
  python timecard_poster.py https://hckz-dev5.fa.ocs.oraclecloud.com my_username 'my_password' Y timecard.csv
  
  # Generate JSON payloads without posting to Oracle
  python timecard_poster.py https://hckz-dev5.fa.ocs.oraclecloud.com my_username 'my_password' N timecard.csv
  
  # Interactive mode - will prompt for all inputs
  python timecard_poster.py
        """)
        sys.exit(0)
    
    main()