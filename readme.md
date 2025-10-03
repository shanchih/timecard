# Timecard to Oracle HCM Converter

A Python script that converts timecard CSV data to JSON payloads and optionally posts them to Oracle HCM REST API.

## Features

* Converts CSV timecard data to Oracle HCM compatible JSON format
* Stores JSON payloads in `/tmp` directory for review and debugging
* Optional posting to Oracle HCM REST API
* Supports command-line arguments and interactive input
* Comprehensive error handling and logging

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

**Generate JSON payloads WITHOUT posting to Oracle:**

```bash
python timecard_poster.py https://hckz-dev5.fa.ocs.oraclecloud.com my_username 'my_password' N timecard.csv
```

**Use a different CSV file path:**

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

### Example CSV:

```csv
Employee No,Time Reporting Date,Time Reporting Code,Duration,Comment
72692800,29-Sep-25,TL Reg Earning,10,
72692800,29-Sep-25,TL Call Out St,2,
72692800,30-Sep-25,TL Reg Earning,9,
72692800,1-Oct-25,TL Reg Earning,7.5,TEST-001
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
      "measure": "10",
      "reporterIdType": "PERSON",
      "reporterId": "72692800",
      "comment": "",
      "operationType": "ADD",
      "referenceDate": "2025-09-29",
      "timeRecordEventAttribute": [
        {
          "attributeName": "PayrollTimeType",
          "attributeValue": "TL Reg Earning"
        }
      ]
    }
  ]
}
```


## File Output

The script saves all generated JSON payloads to the `/tmp` directory:

* **Individual files** : One JSON file per CSV record with timestamp
* Format: `timecard_payload_YYYYMMDD_HHMMSS_NNN.json`
* **Combined file** : All records in a single JSON file
* Format: `timecard_payload_combined_YYYYMMDD_HHMMSS.json`


## API Endpoint

The script posts to the following Oracle HCM REST API endpoint:

```text
{base_url}/hcmRestApi/resources/11.13.18.05/timeRecordEventRequests/
```
