import os
import asyncio
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import Response
from dotenv import load_dotenv
import aioboto3
import json
import time

# Load AWS credentials from .env file
load_dotenv()
AWS_ACCESS_KEY = os.getenv("AWS_ACCESS_KEY_ID")
AWS_ACCESS_KEY_SECRET = os.getenv("AWS_SECRET_ACCESS_KEY")
REGION = "us-east-1"

S3_BUCKET = "face-recognition-input-bucket"
# TODO: Replace YOUR_AWS_ACCOUNT_ID with your actual AWS account ID
REQ_QUEUE_URL = "https://sqs.us-east-1.amazonaws.com/YOUR_AWS_ACCOUNT_ID/face-recognition-request-queue"
RES_QUEUE_URL = "https://sqs.us-east-1.amazonaws.com/YOUR_AWS_ACCOUNT_ID/face-recognition-response-queue"

# Create an aioboto3 session
session = aioboto3.Session()
MAX_CONCURRENT_S3_UPLOADS = 500

# Concurrency semaphore for S3 uploads
s3_semaphore = asyncio.Semaphore(MAX_CONCURRENT_S3_UPLOADS)

# Dict to store pending requests by filename
pending_requests = {}


app = FastAPI()


@app.on_event("startup")
async def on_startup():
    """
    1) Create async S3 & SQS clients.
    2) Start background consumer task.
    """
    # Create async clients
    app.state.s3_client = await session.client(
        "s3",
        aws_access_key_id=AWS_ACCESS_KEY,
        aws_secret_access_key=AWS_ACCESS_KEY_SECRET,
        region_name=REGION,
    ).__aenter__()

    app.state.sqs_client = await session.client(
        "sqs",
        aws_access_key_id=AWS_ACCESS_KEY,
        aws_secret_access_key=AWS_ACCESS_KEY_SECRET,
        region_name=REGION
    ).__aenter__()

    # Start background consumer
    app.state.consumer_task = asyncio.create_task(consume_responses(app))


@app.on_event("shutdown")
async def on_shutdown():
    # Cancel background consumer
    consumer_task = app.state.consumer_task
    consumer_task.cancel()
    try:
        await consumer_task
    except asyncio.CancelledError:
        pass

    # Close S3 & SQS clients
    await app.state.s3_client.__aexit__(None, None, None)
    await app.state.sqs_client.__aexit__(None, None, None)



async def consume_responses(app: FastAPI):
    """
    Consume responses from the response SQS
    """
    sqs_client = app.state.sqs_client

    try:
        while True:
            # Poll for multiple messages
            response = await sqs_client.receive_message(
                QueueUrl=RES_QUEUE_URL,
                MaxNumberOfMessages=10,
                WaitTimeSeconds=1
            )

            if "Messages" in response:
                for message in response["Messages"]:
                    body = json.loads(message["Body"])
                    filename = body.get("filename")
                    result = body.get("result", "Unknown")

                    # If we have a pending request for this filename, set its result
                    if filename in pending_requests:
                        fut = pending_requests.pop(filename)  # Remove from pending request dict
                        if not fut.done():
                            fut.set_result(f"{filename}:{result}")

                    # Delete message from queue
                    await sqs_client.delete_message(
                        QueueUrl=RES_QUEUE_URL,
                        ReceiptHandle=message["ReceiptHandle"]
                    )

            # Sleep
            await asyncio.sleep(0.1)

    except asyncio.CancelledError:
        print("Consumer shutting down.")
    except Exception as e:
        print(f"Error in consumer: {e}")


async def upload_to_s3(file: UploadFile, app: FastAPI):
    async with s3_semaphore:
        try:
            file.file.seek(0)
            s3_key = file.filename
            await app.state.s3_client.upload_fileobj(file.file, S3_BUCKET, s3_key)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"S3 upload error: {e}")


async def send_request_to_sqs(filename: str, app: FastAPI):
    try:
        message = {"filename": filename}
        await app.state.sqs_client.send_message(
            QueueUrl=REQ_QUEUE_URL,
            MessageBody=json.dumps(message),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"SQS send error: {e}")


@app.post("/")
async def upload_file(inputFile: UploadFile = File(...)):
    """
    1) Upload the file to S3
    2) Send a request to the request SQS
    3) Wait for the response from the response SQS
    4) Return the response
    """
    if not inputFile.filename.endswith(".jpg"):
        raise HTTPException(status_code=400, detail="Only .jpg files are allowed")

    filename = inputFile.filename.rsplit(".", 1)[0]

    # Create a pending dict to hold the response
    loop = asyncio.get_running_loop()
    pending_req = loop.create_future()

    pending_requests[filename] = pending_req 

    try:
        await asyncio.gather(
            upload_to_s3(inputFile, app),
            send_request_to_sqs(filename, app),
        )

        result_str = await pending_req

        return Response(content=result_str, media_type="text/plain")

    except Exception as e:
        pending_requests.pop(filename, None)
        raise HTTPException(status_code=500, detail=f"Error: {e}")
