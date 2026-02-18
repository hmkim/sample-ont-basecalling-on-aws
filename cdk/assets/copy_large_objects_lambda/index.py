import boto3
import json
from botocore.client import Config
from boto3.s3.transfer import TransferConfig

transfer_config = TransferConfig(
    max_concurrency=940,
    multipart_chunksize=16777216,
    multipart_threshold=5368709120
)
config = Config(
    max_pool_connections=940,
    retries = {
        'max_attempts': 100
    }
)

def handler(event, context):
    s3_client = boto3.client('s3', config=config)
    
    # Log the entire event for debugging
    print(f"Event: {json.dumps(event, indent=2)}")
    
    # Parse the S3 Batch Operations event
    job = event['job']
    task = event['tasks'][0]

    # CSV format uses Bucket and Key fields
    source_bucket = task['s3Bucket']
    source_key = task['s3Key']

    # Get destination from job parameters or use default
    dest_bucket = job['userArguments']['destBucket']
    dest_prefix = job['userArguments']['destPrefix']
    filename = source_key.split('/')[-1]
    dest_key = f"{dest_prefix}/{filename}"
    
    try:
        # Check if object already exists in destination
        try:
            s3_client.head_object(Bucket=dest_bucket, Key=dest_key)
            # Object exists, skip copy
            return {
                'invocationSchemaVersion': '2.0',
                'treatMissingKeysAs': 'PermanentFailure',
                'invocationId': event['invocationId'],
                'results': [{
                    'taskId': task['taskId'],
                    'resultCode': 'Succeeded',
                    'resultString': f'Object {source_key} already exists, skipped'
                }]
            }
        except Exception:
            # 404 Not Found error thrown if object does not exist and caller has ListBucket permissions. Does not seem
            # to be caught by S3.Client.exceptions.NoSuchKey exception.
            # 403 Forbidden error thrown if object does not exist and caller does not have ListBucket permissions.
            # -> using broad exception to ensure exception is handled
            pass
        
        # Use multipart copy for large files
        copy_source = {'Bucket': source_bucket, 'Key': source_key}
        s3_client.copy(copy_source, dest_bucket, dest_key, Config=transfer_config)
        
        return {
            'invocationSchemaVersion': '2.0',
            'treatMissingKeysAs': 'PermanentFailure',
            'invocationId': event['invocationId'],
            'results': [{
                'taskId': task['taskId'],
                'resultCode': 'Succeeded',
                'resultString': f'Successfully copied {source_key}'
            }]
        }
    except Exception as e:
        return {
            'invocationSchemaVersion': '2.0',
            'treatMissingKeysAs': 'PermanentFailure',
            'invocationId': event['invocationId'],
            'results': [{
                'taskId': task['taskId'],
                'resultCode': 'PermanentFailure',
                'resultString': f'Failed to copy {source_key}: {str(e)}'
            }]
        }