import os
import asyncio
import json
import aioboto3
import subprocess
import time
from dotenv import load_dotenv
from contextlib import asynccontextmanager

# Load AWS credentials from .env file
load_dotenv()

AWS_ACCESS_KEY = os.getenv("AWS_ACCESS_KEY_ID")
AWS_ACCESS_KEY_SECRET = os.getenv("AWS_SECRET_ACCESS_KEY")
REGION = "us-east-1"

S3_INPUT_BUCKET = "face-recognition-input-bucket"
S3_OUTPUT_BUCKET = "face-recognition-output-bucket"
# TODO: Replace YOUR_AWS_ACCOUNT_ID with your actual AWS account ID
REQUEST_QUEUE = "https://sqs.us-east-1.amazonaws.com/YOUR_AWS_ACCOUNT_ID/face-recognition-request-queue"
RESPONSE_QUEUE = "https://sqs.us-east-1.amazonaws.com/YOUR_AWS_ACCOUNT_ID/face-recognition-response-queue"

# Path to face_recognition.py
FACE_RECOGNITION_SCRIPT = "/home/ec2-user/face_recognition.py"

# Create an aioboto3 session
session = aioboto3.Session()

# Keep the S3 and SQS connections open
@asynccontextmanager
async def lifespan():
    async with session.client(
        "s3",
        aws_access_key_id=AWS_ACCESS_KEY,
        aws_secret_access_key=AWS_ACCESS_KEY_SECRET,
        region_name=REGION
    ) as s3_client, session.client(
        "sqs",
        aws_access_key_id=AWS_ACCESS_KEY,
        aws_secret_access_key=AWS_ACCESS_KEY_SECRET,
        region_name=REGION
    ) as sqs_client:

        global app_state
        app_state = {"s3_client": s3_client, "sqs_client": sqs_client}

        yield

# Function to fetch messages from the request queue
async def fetch_sqs_message():
    response = await app_state["sqs_client"].receive_message(
        QueueUrl=REQUEST_QUEUE,
        MaxNumberOfMessages=1,
        WaitTimeSeconds=1
    )
    return response.get("Messages", [])

# Function to delete messages from SQS
async def delete_sqs_message(receipt_handle):
    await app_state["sqs_client"].delete_message(
        QueueUrl=REQUEST_QUEUE,
        ReceiptHandle=receipt_handle
    )

# Function to download an image from S3
async def download_image_from_s3(filename):
    local_path = f"/tmp/{filename}.jpg"
    try:
        await app_state["s3_client"].download_file(S3_INPUT_BUCKET, f"{filename}.jpg", local_path)
        return local_path
    except Exception as e:
        print(f"Error downloading image from S3: {e}")
        return None

# Function to upload recognition results to S3
async def upload_result_to_s3(filename, prediction):
    await app_state["s3_client"].put_object(
        Bucket=S3_OUTPUT_BUCKET,
        Key=filename,
        Body=prediction
    )

# Function to send recognition results to the response SQS
async def send_result_to_sqs(filename, prediction):
    message = {"filename": filename, "result": prediction}
    await app_state["sqs_client"].send_message(
        QueueUrl=RESPONSE_QUEUE,
        MessageBody=json.dumps(message)
    )

# Function to run face_recognition.py script
async def recognize_face(image_path):
    try:
        result = subprocess.run(
            ["python3", FACE_RECOGNITION_SCRIPT, image_path], 
            capture_output=True, 
            text=True
        )
        prediction = result.stdout.strip()
        return prediction if prediction else "Not found"
    except Exception as e:
        return f"Error: {str(e)}"

async def main():
    async with lifespan():
        print("Application Tier Backend Running...")

        while True:
            messages = await fetch_sqs_message()

            if not messages:
                print("No new requests. Sleeping for 5 seconds...")
                await asyncio.sleep(5)
                continue

            for message in messages:
                try:
                    body = json.loads(message["Body"])
                    filename = body["filename"]
                    receipt_handle = message["ReceiptHandle"]

                    print(f"Processing request for: {filename}.jpg")

                    # Download image from S3
                    image_path = await download_image_from_s3(filename)
                    if not image_path:
                        continue

                    # Run face recognition script
                    prediction = await recognize_face(image_path)

                    # Upload result to output S3 bucket
                    await upload_result_to_s3(filename, prediction)

                    # Send result to response SQS
                    await send_result_to_sqs(filename, prediction)

                    # Delete message from SQS
                    await delete_sqs_message(receipt_handle)

                    # print(f"Completed: {filename} -> {prediction}")

                except Exception as e:
                    print(f"Error processing request: {e}")

            await asyncio.sleep(0.1)

if __name__ == "__main__":
    asyncio.run(main())
