# Elastic Face Recognition Service on AWS

A scalable, cloud-native face recognition service built on AWS infrastructure that automatically scales based on demand. The system processes uploaded images to identify faces using a pre-trained machine learning model and returns results in real-time.

## 🏗️ Architecture

This project implements a **3-tier elastic architecture**:

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────┐
│   Web Tier      │    │  Application    │    │  Storage Tier   │
│                 │    │     Tier        │    │                 │
│ ┌─────────────┐ │    │ ┌─────────────┐ │    │ ┌─────────────┐ │
│ │  FastAPI    │ │    │ │ Controller  │ │    │ │ S3 Buckets  │ │
│ │   Server    │ │◄──►│ │(Auto-scale) │ │    │ │             │ │
│ └─────────────┘ │    │ └─────────────┘ │    │ └─────────────┘ │
│                 │    │ ┌─────────────┐ │    │ ┌─────────────┐ │
│                 │    │ │  Backend    │ │    │ │ SQS Queues  │ │
│                 │    │ │(Processing) │ │    │ │             │ │
│                 │    │ └─────────────┘ │    │ └─────────────┘ │
└─────────────────┘    └─────────────────┘    └─────────────────┘
```

### Components

- **Web Tier**: FastAPI server handling HTTP requests and file uploads
- **Controller**: Monitors SQS queue depth and auto-scales EC2 instances (0-15 instances)
- **App Tier Backend**: Processes face recognition requests using a pre-trained model
- **Storage**: S3 buckets for input/output images and SQS queues for request/response handling

## ✨ Features

- **Elastic Auto-scaling**: Automatically scales from 0 to 15 EC2 instances based on queue depth
- **High Throughput**: Supports up to 500 concurrent image uploads
- **Real-time Processing**: Asynchronous request-response pattern with SQS queues
- **RESTful API**: Simple HTTP endpoint for image upload and face recognition
- **Cloud-native**: Fully serverless architecture using AWS managed services
- **Fault Tolerant**: Graceful error handling and automatic resource cleanup

## 🔧 Technologies Used

- **Backend**: Python 3.8+, FastAPI, asyncio
- **AWS Services**: EC2, S3, SQS
- **Libraries**: aioboto3, python-dotenv
- **Face Recognition**: Custom face recognition model (face_recognition.py)

## 📋 Prerequisites

- AWS Account with appropriate permissions
- Python 3.8+
- AWS CLI configured
- Face recognition model file (`face_recognition.py`)

## 🚀 Setup Instructions

### 1. AWS Resources Setup

**⚠️ Important**: Before proceeding, you'll need to update the AWS account ID in the code files. Replace `YOUR_AWS_ACCOUNT_ID` with your actual AWS account ID in:

- `web-tier/server.py`
- `web-tier/controller.py`
- `app-tier/backend.py`

Create the following AWS resources:

#### S3 Buckets

```bash
# Input bucket for uploaded images
aws s3 mb s3://face-recognition-input-bucket

# Output bucket for results
aws s3 mb s3://face-recognition-output-bucket
```

#### SQS Queues

```bash
# Request queue
aws sqs create-queue --queue-name face-recognition-request-queue

# Response queue
aws sqs create-queue --queue-name face-recognition-response-queue
```

#### EC2 Instances

- Create 15 EC2 instances with tag `Name: app-tier-instance*`
- Install Python 3.8+, required libraries, and face recognition model
- Configure instances to run `backend.py` on startup

### 2. Environment Configuration

**⚠️ Important**: Before proceeding, you'll need to update the AWS account ID in the code files. Replace `YOUR_AWS_ACCOUNT_ID` with your actual AWS account ID in:

- `web-tier/server.py`
- `web-tier/controller.py`
- `app-tier/backend.py`

Create a `.env` file in the project root:

```env
AWS_ACCESS_KEY_ID=your_access_key_here
AWS_SECRET_ACCESS_KEY=your_secret_key_here
```

### 3. Install Dependencies

```bash
pip install fastapi uvicorn aioboto3 python-dotenv python-multipart
```

### 4. Deploy Components

#### Web Tier

```bash
cd web-tier
uvicorn server:app --host 0.0.0.0 --port 8000
```

#### Controller (Auto-scaling)

```bash
cd web-tier
python controller.py
```

#### App Tier Backend (on each EC2 instance)

```bash
cd app-tier
python backend.py
```

## 📖 Usage

### Upload Image for Face Recognition

```bash
curl -X POST "http://your-server:8000/" \
     -H "accept: text/plain" \
     -H "Content-Type: multipart/form-data" \
     -F "inputFile=@image.jpg"
```

### Response Format

The service returns a plain text response:

```
filename:recognized_person_name
```

## 📁 Project Structure

```
Elastic Face Recognition Service on AWS/
├── web-tier/
│   ├── server.py          # FastAPI web server
│   └── controller.py      # Auto-scaling controller
├── app-tier/
│   └── backend.py         # Face recognition processing backend
├── credentials/
│   └── credentials.txt    # AWS credentials (excluded from git)
└── README.md
```

## 🔄 Workflow

1. **Upload**: Client uploads JPG image via REST API
2. **Storage**: Image uploaded to S3 input bucket
3. **Queue**: Request message sent to SQS request queue
4. **Scale**: Controller monitors queue and auto-scales EC2 instances
5. **Process**: Backend instances download image, run face recognition
6. **Store**: Results uploaded to S3 output bucket
7. **Respond**: Response sent via SQS response queue back to client
8. **Scale Down**: Controller scales down instances when queue is empty

## ⚙️ Configuration

### Required Configuration Updates

**⚠️ CRITICAL**: Before running this project, you must update the following in your code files:

1. **AWS Account ID**: Replace `YOUR_AWS_ACCOUNT_ID` with your actual AWS account ID in:

   - `web-tier/server.py` (lines 18-19)
   - `web-tier/controller.py` (line 20)
   - `app-tier/backend.py` (lines 20-21)

2. **AWS Credentials**: Create a `.env` file with your AWS credentials:
   ```env
   AWS_ACCESS_KEY_ID=your_access_key_here
   AWS_SECRET_ACCESS_KEY=your_secret_key_here
   ```

### Key Configuration Parameters

- **MAX_INSTANCES**: 15 (maximum EC2 instances)
- **MAX_CONCURRENT_S3_UPLOADS**: 500 (concurrent upload limit)
- **CHECK_INTERVAL**: 0.1 seconds (queue monitoring frequency)
- **Supported File Types**: JPG images only

### AWS Resource Specifications

- **Region**: us-east-1
- **S3 Buckets**:
  - Input: `face-recognition-input-bucket`
  - Output: `face-recognition-output-bucket`
- **SQS Queues**:
  - Request: `face-recognition-request-queue`
  - Response: `face-recognition-response-queue`

## 🔒 Security Considerations

- **Never commit credentials**: The `credentials/` folder is excluded from git via `.gitignore`
- Store AWS credentials securely in `.env` files (use IAM roles in production)
- Implement proper authentication for the web API
- Configure S3 bucket policies and SQS permissions appropriately
- Use VPC and security groups for EC2 instances

## 📊 Performance

- **Throughput**: Handles high concurrent load with async processing
- **Scalability**: Auto-scales from 0-15 instances based on demand
- **Latency**: Real-time response via WebSocket-like SQS polling
- **Cost-Effective**: Pay-per-use model with automatic scale-down

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests if applicable
5. Submit a pull request

## 📄 License

This project is licensed under the MIT License - see the LICENSE file for details.

## 📞 Contact

For questions or support, please open an issue in the GitHub repository.

---

**Note**: Make sure to replace placeholder values (AWS credentials, bucket names, etc.) with your actual AWS resource identifiers before deployment.
