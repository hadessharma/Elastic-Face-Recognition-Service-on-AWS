import os
import asyncio
import aioboto3
import time
from dotenv import load_dotenv
from contextlib import asynccontextmanager

# Load AWS credentials from .env file
load_dotenv()

AWS_ACCESS_KEY = os.getenv("AWS_ACCESS_KEY_ID")
AWS_ACCESS_KEY_SECRET = os.getenv("AWS_SECRET_ACCESS_KEY")
REGION = "us-east-1"

MAX_INSTANCES = 15        # Maximum allowed instances
CHECK_INTERVAL = 0.1       # Check the queue every 1 second

# TODO: Replace YOUR_AWS_ACCOUNT_ID with your actual AWS account ID
REQUEST_QUEUE = "https://sqs.us-east-1.amazonaws.com/YOUR_AWS_ACCOUNT_ID/face-recognition-request-queue"
TAG_NAME = "app-tier-instance"  # Name prefix for your 15 pre-created instances

# Create an aioboto3 session
session = aioboto3.Session()

@asynccontextmanager
async def lifespan():
    async with session.client(
        "sqs",
        aws_access_key_id=AWS_ACCESS_KEY,
        aws_secret_access_key=AWS_ACCESS_KEY_SECRET,
        region_name=REGION
    ) as sqs_client, session.client(
        "ec2",
        aws_access_key_id=AWS_ACCESS_KEY,
        aws_secret_access_key=AWS_ACCESS_KEY_SECRET,
        region_name=REGION
    ) as ec2_client:
        global app_state
        app_state = {"sqs_client": sqs_client, "ec2_client": ec2_client}
        yield

async def get_sqs_queue_length():
    """Return the approximate number of messages in the SQS request queue."""
    response = await app_state["sqs_client"].get_queue_attributes(
        QueueUrl=REQUEST_QUEUE,
        AttributeNames=["ApproximateNumberOfMessages"]
    )
    visible = int(response["Attributes"].get("ApproximateNumberOfMessages", 0))

    # Only check for invisible if visible is 0
    if visible == 0:
        response = await app_state["sqs_client"].get_queue_attributes(
            QueueUrl=REQUEST_QUEUE,
            AttributeNames=["ApproximateNumberOfMessagesNotVisible"]
        )
        invisible = int(response["Attributes"].get("ApproximateNumberOfMessagesNotVisible", 0))
    else:
        invisible = 0

    return visible + invisible

async def count_running_instances():
    """Return the count of instances in running or pending states."""
    response = await app_state["ec2_client"].describe_instances(
        Filters=[
            {"Name": "tag:Name", "Values": [f"{TAG_NAME}*"]},
            {"Name": "instance-state-name", "Values": ["running", "pending"]}
        ]
    )
    return sum(len(reservation["Instances"]) for reservation in response["Reservations"])

async def get_stopped_instances():
    """Return a list of stopped instance IDs for the app tier."""
    response = await app_state["ec2_client"].describe_instances(
        Filters=[
            {"Name": "tag:Name", "Values": [f"{TAG_NAME}*"]},
            {"Name": "instance-state-name", "Values": ["stopped"]}
        ]
    )
    return [instance["InstanceId"] for res in response["Reservations"] for instance in res["Instances"]]

async def get_running_instance_ids():
    """Return a list of running instance IDs for the app tier."""
    response = await app_state["ec2_client"].describe_instances(
        Filters=[
            {"Name": "tag:Name", "Values": [f"{TAG_NAME}*"]},
            {"Name": "instance-state-name", "Values": ["running"]}
        ]
    )
    return [instance["InstanceId"] for res in response["Reservations"] for instance in res["Instances"]]

async def start_instances(instance_ids):
    """Start the given list of stopped instance IDs."""
    if instance_ids:
        print(f"Scaling up. Starting instances: {instance_ids}")
        await app_state["ec2_client"].start_instances(InstanceIds=instance_ids)

async def stop_instances(instance_ids):
    """Stop the given list of running instance IDs."""
    if instance_ids:
        print(f"Scaling down. Stopping instances: {instance_ids}")
        await app_state["ec2_client"].stop_instances(InstanceIds=instance_ids)

async def monitor_queue():
    async with lifespan():
        while True:
            pending_requests = await get_sqs_queue_length()
            running_instances = await count_running_instances()
            
            # print(
            #     f"Pending Requests: {pending_requests}, Running Instances: {running_instances}, Stopped Instances: {len(stopped_instances)}"
            # )

            # Scale OUT
            if pending_requests > 0 and running_instances < MAX_INSTANCES:
                stopped_instances = await get_stopped_instances()
                if not stopped_instances:
                    print("No stopped instances available to start!")
                else:
                    additional_needed = min(pending_requests, MAX_INSTANCES - running_instances, len(stopped_instances))
                    to_start = stopped_instances[:additional_needed]
                    await start_instances(to_start)


            # Scale IN
            elif pending_requests == 0 and running_instances > 0:
                running_ids = await get_running_instance_ids()
                if running_ids:
                    await stop_instances(running_ids)


            await asyncio.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    asyncio.run(monitor_queue())
