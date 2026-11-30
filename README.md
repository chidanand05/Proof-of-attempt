PROOF OF ATTEMPT

When a Portal Fails, Your Proof Doesn’t.

A privacy-first, tamper-evident platform for documenting user-reported incidents involving digital public-service portals.

<p align="center">
  <a href="https://staging.d2nq4wieu6xusj.amplifyapp.com/">
    <strong>🚀 LIVE PROTOTYPE</strong>
  </a>
  &nbsp; | &nbsp;
  <a href="https://drive.google.com/file/d/155Xp7OIN8LU271trvmKVauCl-66XVwH2/view">
    <strong>🎥 WATCH DEMO</strong>
  </a>
  &nbsp; | &nbsp;
  <a href="https://github.com/chidanand05/Proof-of-attempt">
    <strong>💻 SOURCE CODE</strong>
  </a>
</p>

⸻

1. Project Overview

Citizens increasingly depend on online portals for examinations, registrations, applications, payments and other essential services.

When a portal becomes unavailable or a transaction fails, users may struggle to preserve a structured record of their attempted interaction.

PROOF OF ATTEMPT addresses this problem by allowing users to document reported incidents and generate tamper-evident digital receipts.

The platform captures an incident report, generates a SHA-256 fingerprint, links the record to a hash chain and provides a verification mechanism.

Our Objective:

Preserve evidence of an attempted interaction, even when the portal experience fails.

⸻

2. Problem Statement

Users may encounter situations such as:

* Payment deducted but application status not updated.
* Examination or registration portal unavailable.
* Application submission interrupted.
* Portal errors during important deadlines.
* Uncertainty about whether an attempted action was recorded.

In these situations, users may have difficulty maintaining a structured record of the incident and the time at which it occurred.

PROOF OF ATTEMPT provides a consistent documentation and integrity-verification workflow for these situations.

⸻

3. Live Demonstration

Explore the project through the following resources:

Resource	Link
Live Application	Launch PROOF OF ATTEMPT
Demo Video	Watch Project Demonstration
GitHub Repository	View Source Code

⸻

4. How It Works

1. Portal Monitoring – Portal availability information is collected through monitoring components.
2. Incident Reporting – Users submit reports containing portal information, incident category, timestamp and description.
3. Record Generation – The backend validates the submitted information and creates a structured incident record.
4. Cryptographic Fingerprinting – A SHA-256 fingerprint is generated from the canonical record.
5. Hash-Linked Ledger – The record is linked to the preceding ledger record.
6. Digital Receipt – A receipt is generated with an identifier, incident details, timestamp and fingerprint.
7. Verification – The verification endpoint checks the record fingerprint and applicable chain linkage.

⸻

5. Key Features

* Structured incident reporting.
* Portal status information.
* SHA-256 record fingerprinting.
* Hash-linked record integrity.
* Digital receipt generation.
* Receipt verification.
* Privacy-conscious payment incident handling.
* Automated portal monitoring architecture.
* AWS serverless backend.

⸻

6. AWS Architecture

The platform uses AWS services for backend processing, storage, monitoring and deployment.

AWS Service	Purpose
AWS Lambda	Serverless backend functions
Amazon API Gateway	HTTP API endpoints
Amazon DynamoDB	Incident and ledger data storage
Amazon S3	Supports storage and evidence-anchoring functionality
Amazon EventBridge	Scheduled monitoring events
AWS SAM	Infrastructure definition and deployment
AWS Amplify	HTTPS frontend hosting

Deployment Region: Asia Pacific (Mumbai) — ap-south-1

Architecture Flow

                    USER
                      |
                      v
          React + TypeScript Frontend
                      |
                      v
              Amazon API Gateway
                      |
                      v
                 AWS Lambda
                      |
             +--------+--------+
             |        |        |
             v        v        v
          DynamoDB    S3   EventBridge
             |
             v
       Hash-Linked Records
             |
             v
       Receipt Verification

⸻

7. Technology Stack

Frontend

* React
* TypeScript
* Vite
* Tailwind CSS
* Motion

Backend

* Python
* AWS Lambda
* AWS SAM
* Amazon API Gateway

Storage and Integrity

* Amazon DynamoDB
* Amazon S3
* SHA-256
* Hash-linked records

Deployment

* AWS Amplify
* AWS SAM
* Amazon S3
* Amazon EventBridge

⸻

8. Privacy and Security

Privacy is an important design consideration.

* Backend validation of submitted incident information.
* Payment amounts and transaction identifiers are rejected by report validation logic.
* SHA-256 fingerprints support integrity checking.
* Hash-linked records help detect modifications.
* Environment files containing local configuration are excluded from version control.
* Deployment secrets are supplied through parameters rather than committed credentials.

The platform is designed to document user-reported incidents, not independently establish the truth of an incident.

⸻

9. Repository Structure

Proof-of-attempt/
│
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── components/
│   │   ├── lib/
│   │   ├── App.tsx
│   │   ├── index.css
│   │   └── main.tsx
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.ts
│
├── src/
│   ├── anchor.py
│   ├── common.py
│   ├── ingest.py
│   ├── mock.py
│   ├── portals.json
│   ├── probe.py
│   ├── receipt.py
│   ├── report.py
│   ├── status.py
│   └── verify.py
│
├── tests/
│   └── test_core.py
│
├── template.yaml
├── samconfig.toml
├── .gitignore
└── README.md

⸻

10. Run Locally

Prerequisites

* Node.js and npm
* Python 3
* AWS SAM CLI
* AWS CLI configured for deployment

Frontend Setup

Step 1: Clone the repository

git clone https://github.com/chidanand05/Proof-of-attempt.git
cd Proof-of-attempt

Step 2: Install frontend dependencies

cd frontend
npm ci

Step 3: Configure the API endpoint

Create or update the frontend .env file:

VITE_API_BASE_URL=https://r9uvm53ct4.execute-api.ap-south-1.amazonaws.com/prod

Step 4: Run the development server

npm run dev

Open the local development URL displayed in the terminal.

Step 5: Create a production build

npm run build

Backend Testing

From the repository root:

python3 -m pip install pytest
python3 -m pytest tests/test_core.py -v

AWS Deployment

Review template.yaml and samconfig.toml before deployment.

Replace placeholder secret parameters with secure values. Never commit actual secrets or credentials.

Build and deploy:

sam build
sam deploy --guided

Deployment requires an appropriately configured AWS account and permissions.

⸻

11. Testing Results

Backend unit tests were executed successfully.

Metric	Result
Total Tests	51
Passed	51
Failed	0
Execution Time	0.09 seconds

Test Coverage

* Genesis record and hash-chain behavior.
* Multiple receipts and cross-date chains.
* Tamper detection.
* Previous-hash validation.
* Merkle root recomputation.
* Concurrent submission behavior.
* Demo input validation.
* Payment data privacy validation.
* Receipt ID generation.
* XSS escaping.

These results represent backend unit tests, not independent security certification or complete production integration testing.

An integration test also verified report submission, receipt generation, SHA-256 fingerprint generation and previous-record linkage. The tested record returned a valid chain-integrity result while its daily Merkle anchor was pending generation.

⸻

12. Demo Video

The project demonstration showcases:

1. Introduction and problem statement.
2. Live application overview.
3. Incident report submission.
4. Digital receipt generation.
5. SHA-256 fingerprint.
6. Receipt verification.
7. AWS architecture and implementation.

Watch the complete demonstration:

<p align="center">
  <a href="https://drive.google.com/file/d/155Xp7OIN8LU271trvmKVauCl-66XVwH2/view">
    <strong>▶ WATCH PROOF OF ATTEMPT DEMO</strong>
  </a>
</p>

⸻

13. Important Limitations

PROOF OF ATTEMPT records and verifies the integrity of submitted information.

A successful verification means that the stored record matches its cryptographic fingerprint and applicable chain checks.

It does not independently prove:

* That the reported incident actually occurred.
* That a government portal officially received the report.
* That a payment was successfully processed or refunded.
* That a government department acknowledged the incident.

Portal availability information is not equivalent to official portal confirmation.

⸻

14. Project Information

Detail	Information
Project	PROOF OF ATTEMPT
Event	AWS HACKATHON 2026
Category	Digital Public Infrastructure / Civic Technology
Cloud Platform	Amazon Web Services
Deployment Region	ap-south-1
Frontend Hosting	AWS Amplify
Repository	chidanand05/Proof-of-attempt

Project Links

* Live Prototype: https://staging.d2nq4wieu6xusj.amplifyapp.com/
* Demo Video: https://drive.google.com/file/d/155Xp7OIN8LU271trvmKVauCl-66XVwH2/view
* GitHub: https://github.com/chidanand05/Proof-of-attempt

⸻

<p align="center">
  <strong>PROOF OF ATTEMPT</strong><br>
  <em>When a Portal Fails, Your Proof Doesn’t.</em>
</p>
