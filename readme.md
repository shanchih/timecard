# Timecard to Oracle HCM Converter

A Python script that converts timecard CSV data to JSON payloads and optionally posts them to Oracle HCM REST API.

## Features

* Converts CSV timecard data to Oracle HCM compatible JSON format
* Stores JSON payloads in `/tmp` directory for review and debugging
* Optional posting to Oracle HCM REST API
* Automatic Project and Task ID lookup and mapping
* Comprehensive logging to files and mapping
* Supports command-line arguments and interactive input
* Comprehensive error handling and loggingI
* Support for project-related attributes (PJC_SYSTEM_LINKAGE_FUNCTION, PJC_EXPENDITURE_TYPE_ID, PJC_EXPENDITURE_TYPE_NAME)

## Prerequisites

* Python 3.6+
* Required Python packages: `requests`

## Installation

1. Clone or download the script to your local machine
2. Install required dependencies:

```bash
pip install requests
```

## Usage

### Command Line Arguments

```bash
python timecard_poster.py [base_url] [username] [password] [post_flag] [csv_file]
```

#### Parameters:

* `base_url` - Oracle base URL (e.g., `https://hckz-dev5.fa.ocs.oraclecloud.com`)
* `username` - Your username for authentication
* `password` - Your password (enclose in single quotes if it contains special characters)
* `post_flag` - Whether to post to Oracle: `Y` to post, `N` to generate JSON only
* `csv_file` - Path to the timecard CSV file

#### Examples:

**Generate JSON payloads AND post to Oracle:**

```bash
python timecard_poster.py https://hckz-dev5.fa.ocs.oraclecloud.com my_username 'my_password' Y timecard.csv
```


```bash
python timecard_poster.py https://hckz-dev5.fa.ocs.oraclecloud.com my_username 'my_password' Y timecard.csv 100
```


```bash
python timecard_poster.py https://hckz-dev5.fa.ocs.oraclecloud.com my_username 'my_password' Y /path/to/my_timecard.csv
```

### Help

View usage instructions:

```bash
python timecard_poster.py --help
```

## CSV Format

The script expects a CSV file with the following columns:

* `Employee No` - Employee identifier
* `Time Reporting Date` - Date in format `DD-MMM-YY` (e.g., `29-Sep-25`)
* `Time Reporting Code` - Payroll time type (e.g., `TL Reg Earning`)
* `Duration` - Hours worked (numeric value)
* `Comment` - Optional comments
* `Project Name` - Project name for project/task mapping (optional)
* `Task` - Task number for project/task mapping (optional)
* `PJC_SYSTEM_LINKAGE_FUNCTION` - System linkage function (required for project records)
* `PJC_EXPENDITURE_TYPE_ID` - Expenditure type ID (required for project records)
* `PJC_EXPENDITURE_TYPE_NAME` - Expenditure type name (required for project records)



### Example CSV:

```csv
Employee No,Time Reporting Date,Time Reporting Code,Duration,COMMENT,Project Name,Task,PJC_SYSTEM_LINKAGE_FUNCTION,PJC_EXPENDITURE_TYPE_ID,PJC_EXPENDITURE_TYPE_NAME
4855508,29-Sep-25,TL Reg Earning,8,,VSY Start Testing,100002,ST,300000100863737,300000100863737 - ST
4855508,30-Sep-25,TL Reg Earning,8,,VDCVSY2,3000,ST,300000100863737,300000100863737 - ST
72692800,29-Sep-25,Work Time,10,,,,,,
72692800,29-Sep-25,TL Call Out St,2,,,,,,
```

## JSON Output

The script converts CSV records to JSON payloads in the following format:

```json
{
  "processInline": "N",
  "processMode": "TIME_SUBMIT",
  "timeRecordEvent": [
    {
      "startTime": "2025-09-29T00:00:00.000-08:00",
      "stopTime": "",
      "measure": "8",
      "reporterIdType": "PERSON",
      "reporterId": "4855508",
      "comment": "",
      "operationType": "ADD",
      "referenceDate": "2025-09-29",
      "timeRecordEventAttribute": [
        {
          "attributeName": "PayrollTimeType",
          "attributeValue": "TL Reg Earning"
        },
        {
          "attributeName": "PJC_PROJECT_ID",
          "attributeValue": "300000100248207"
        },
        {
          "attributeName": "PJC_TASK_ID",
          "attributeValue": "100000207620373"
        },
        {
          "attributeName": "PJC_SYSTEM_LINKAGE_FUNCTION",
          "attributeValue": "ST"
        },
        {
          "attributeName": "PJC_EXPENDITURE_TYPE_ID",
          "attributeValue": "300000100863737"
        },
        {
          "attributeName": "PJC_EXPENDITURE_TYPE_NAME",
          "attributeValue": "300000100863737 - ST"
        }
      ]
    }
  ]
}
```

## File Output

### JSON Payloads

The script saves all generated JSON payloads to the `./tmp` directory:

* **Individual files** : One JSON file per CSV record with timestamp
* Format: `timecard_payload_YYYYMMDD_HHMMSS_NNN.json`
* **Combined file** : All records in a single JSON file
* Format: `timecard_payload_combined_YYYYMMDD_HHMMSS.json`

### Log Files

The script creates comprehensive log files in the `./logs` directory:

* **Main Log** : `timecard_poster_YYYYMMDD_HHMMSS.log` - All log messages
* **Error Log** : `timecard_errors_YYYYMMDD_HHMMSS.log` - Only warnings and errors
* **Lookup Failures Log** : `project_task_lookup_failures_YYYYMMDD_HHMMSS.log` - Project/Task lookup issues
* **Lookup Failures CSV** : `lookup_failures_YYYYMMDD_HHMMSS.csv` - Detailed lookup failures for troubleshooting
* **Posting Failures CSV** : `posting_failures_YYYYMMDD_HHMMSS.csv` - Records that failed to post to Oracle


## Project and Task Mapping

The script automatically maps Project Names and Task Numbers to their corresponding Oracle IDs:

1. **Project Lookup** : Queries `ProjectId` using ProjectName via REST API:

```
GET {base_url}/fscmRestApi/resources/latest/projects?q=ProjectName={ProjectName}
```


1. **Task Lookup** : Queries `TaskId` using ProjectId and TaskNumber via REST API:

```text
GET {base_url}/fscmRestApi/resources/latest/projects/{ProjectId}/child/Tasks?q=TaskNumber={TaskNumber}
```


## API Endpoints

The script uses the following Oracle HCM REST API endpoints:

* **Time Record Submission** :

```text
  {base_url}/hcmRestApi/resources/11.13.18.05/timeRecordEventRequests/
```

* **Project Lookup** :

```text
  {base_url}/fscmRestApi/resources/latest/projects?q=ProjectName={ProjectName}
```

* **Task Lookup** :

```text
  {base_url}/fscmRestApi/resources/latest/projects/{ProjectId}/child/Tasks?q=TaskNumber={TaskNumber}
```


## Batch Processing

* **Default Batch Size** : 500 records per batch
* **Configurable** : Batch size can be specified as an input parameter
* **Fallback Mechanism** : If batch posting fails, individual record posting is attempted
* **Rate Limiting** : Small delays between batches to avoid overwhelming the API



The script posts to the following Oracle HCM REST API endpoint:

```text
{base_url}/hcmRestApi/resources/11.13.18.05/timeRecordEventRequests/
```
