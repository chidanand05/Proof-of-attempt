PROOF OF ATTEMPT

Privacy-First, Tamper-Evident Incident Documentation Platform

AWS HACKATHON 2026

A privacy-first platform that helps users document and independently verify their reported experiences with Indian government portals through cryptographic fingerprints and a hash-linked evidence ledger.

<p align="center">

Live Prototype ·
GitHub Repository ·
Watch Demo Video

</p>

⸻

1. Project Overview

PROOF OF ATTEMPT is a privacy-focused incident documentation and verification platform designed to help users create tamper-evident records of their reported interactions with Indian government portals.

Users sometimes encounter problems such as:

* Government portals becoming unavailable during important application periods.
* Payment failures or payment deductions without corresponding application updates.
* Application submission failures.
* Unexpected portal errors and interrupted workflows.

These incidents can leave users without a reliable record of what they experienced.

PROOF OF ATTEMPT addresses this problem by allowing users to document an incident, generate a cryptographic fingerprint, and verify whether the stored record maintains its integrity.

The platform does not claim that a user-reported incident is officially acknowledged or independently proven to have occurred. It provides a tamper-evident record of the submitted report and its verification status.

⸻

2. Problem Statement

Users interacting with government portals may experience technical failures during important processes, including examinations, admissions, scholarships, and application submissions.

Common challenges include:

* Lack of reliable documentation of portal-related failures.
* Difficulty retaining evidence of interrupted transactions.
* No simple way to check whether a previously submitted incident record has been modified.
* Limited transparency regarding portal availability observations.

PROOF OF ATTEMPT introduces a structured approach to incident reporting, cryptographic fingerprinting, and record-integrity verification.

⸻

3. Proposed Solution

The platform provides a complete workflow for documenting and verifying user-reported portal incidents.

Core workflow

1. Portal Monitoring: Collect portal availability observations.
2. Incident Reporting: Allow users to submit details about an incident.
3. Privacy Protection: Keep sensitive payment amount and transaction-reference information in the user’s browser.
4. Cryptographic Fingerprinting: Generate a SHA-256 fingerprint for the submitted report.
5. Tamper-Evident Ledger: Store reports in a hash-linked record structure.
6. Receipt Generation: Generate a unique receipt containing the report’s identifying and verification information.
7. Verification: Allow users to check record integrity using the receipt identifier.

⸻

4. Live Demonstration

Explore the deployed application:

Live Application:
https://staging.d2nq4wieu6xusj.amplifyapp.com/

Demo Video:
Watch PROOF OF ATTEMPT – Live Demonstration

The demonstration showcases the platform’s portal intelligence, incident reporting workflow, receipt generation, and verification capabilities.

⸻

5. Key Features

Portal Intelligence

* Monitors selected Indian government portals.
* Displays portal availability information.
* Maintains recent portal observations.
* Provides visibility into portal operational status.

Incident Reporting

* Supports structured incident categories.
* Captures user-provided incident descriptions.
* Associates reports with the selected portal.
* Generates a unique report receipt.

Privacy-First Design

* Payment amount remains browser-local.
* Transaction references remain browser-local.
* Sensitive payment information is not included in the incident-report API payload.
* Users retain control over the information they provide.

Cryptographic Integrity

* Uses SHA-256 hashing.
* Maintains hash-linked records.
* Supports record fingerprint verification.
* Provides verification outcomes based on available integrity checks.

Digital Receipts

* Generates unique receipt identifiers.
* Displays report metadata and cryptographic fingerprints.
* Supports printable receipts.

Record Verification

* Allows verification using a receipt identifier.
* Checks the stored record fingerprint.
* Checks previous-record linkage.
* Reports anchor status separately when applicable.

⸻

6. AWS Architecture

The project uses AWS serverless services to support its backend, data storage, monitoring, and deployment.

AWS Service	Purpose
AWS Lambda	Executes backend functions for reporting, verification, monitoring, and related operations.
Amazon API Gateway	Exposes backend functionality through HTTP API endpoints.
Amazon DynamoDB	Stores incident records, ledger metadata, and monitoring observations.
Amazon S3	Supports storage and evidence-anchoring functionality.
Amazon EventBridge	Supports scheduled monitoring events.
AWS SAM	Defines and deploys serverless infrastructure.
AWS Amplify	Hosts the frontend application.

Architecture Flow

                 USER
                  |
                  v
          React + TypeScript
             Frontend
                  |
                  v
           Amazon API Gateway
                  |
                  v
             AWS Lambda
                  |
       +----------+----------+
       |          |          |
       v          v          v
   DynamoDB      S3      EventBridge
   Ledger      Storage    Scheduling
       |
       v
  Hash-Linked Records
       |
       v
  Verification API
       |
       v
  Digital Receipt

⸻

7. Technology Stack

Frontend

* React
* TypeScript
* Vite
* Tailwind CSS

Backend

* Python
* AWS Lambda
* Amazon API Gateway

Database and Storage

* Amazon DynamoDB
* Amazon S3

Cloud and Deployment

* AWS Amplify
* AWS SAM
* Amazon EventBridge

Security and Integrity

* SHA-256 cryptographic hashing
* Hash-linked ledger structure
* Record-integrity verification

Development and Testing

* Git
* GitHub
* Python testing framework
* AWS CLI

⸻

8. Privacy and Security

Privacy is a core design principle of PROOF OF ATTEMPT.

The platform follows these principles:

* Payment amounts are retained locally in the browser.
* Transaction references are retained locally in the browser.
* Sensitive payment information is excluded from the incident-report API payload.
* Submitted incident records receive cryptographic fingerprints.
* Hash-linked records support tamper-evidence checks.
* Verification results communicate the status of available integrity checks.

Important: A valid cryptographic fingerprint establishes consistency of the stored record. It does not independently prove that the reported real-world incident occurred.

⸻

9. Repository Structure

Proof-of-attempt/
│
├── frontend/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── api.ts
│   │   └── index.css
│   │
│   ├── public/
│   ├── package.json
│   └── vite.config.ts
│
├── src/
│   ├── common.py
│   ├── report.py
│   └── Lambda backend handlers
│
├── tests/
│   └── test_core.py
│
├── template.yaml
├── samconfig.toml
└── README.md

⸻

10. Run Locally

Prerequisites

* Node.js and npm
* Python 3
* AWS CLI
* AWS SAM CLI
* An AWS account with the required permissions

Step 1: Clone the Repository

git clone https://github.com/chidanand05/Proof-of-attempt.git
cd Proof-of-attempt

Step 2: Install Frontend Dependencies

cd frontend
npm install

Step 3: Configure the API Endpoint

Create or update the frontend .env file:

VITE_API_BASE_URL=https://r9uvm53ct4.execute-api.ap-south-1.amazonaws.com/prod

Step 4: Start the Frontend

npm run dev

Open the local development URL displayed in the terminal.

Step 5: Build the Frontend

npm run build

Step 6: Build the AWS SAM Application

From the project root:

sam build

Step 7: Deploy the Backend

sam deploy

Ensure AWS credentials and deployment configuration are set up before deploying.

⸻

11. Testing Results

The project includes backend tests covering important application functionality.

Test Metric	Result
Total Tests	51
Passed	51
Failed	0
Reported Test Runtime	0.09 seconds

An integration test was also performed against the deployed API.

The test covered:

* Incident-report submission.
* Receipt generation.
* SHA-256 fingerprint generation.
* Record verification.
* Previous-record linkage verification.

The tested record returned a valid chain-integrity result.

Anchor status: The verification response indicated that the daily Merkle anchor was pending generation at the time of the test. Therefore, the record’s chain integrity was verified, but its Merkle anchor was not yet verified.

These results represent project testing and are not a claim of independent security certification or production-scale validation.

⸻

12. Important Limitations

PROOF OF ATTEMPT is an incident documentation and record-integrity platform.

It does not:

* Guarantee that a government portal will remain available.
* Guarantee that a reported payment or application failure occurred.
* Provide official acknowledgement from government departments.
* Replace official grievance-redressal systems.
* Independently verify the truth of user-submitted descriptions.
* Claim that a pending Merkle anchor has already been verified.

A cryptographically valid record demonstrates the integrity of the stored information and its available chain relationships, not the factual accuracy of the original report.

⸻

13. Project Information

Project Name: PROOF OF ATTEMPT
Event: AWS HACKATHON 2026
Category: Cloud Computing | Serverless Architecture | Privacy | Data Integrity

Live Prototype:
https://staging.d2nq4wieu6xusj.amplifyapp.com/

GitHub Repository:
https://github.com/chidanand05/Proof-of-attempt

Demo Video:
https://drive.google.com/file/d/1JYWr1ger9_NEq8usMqmFJl1FNCFwDoge/view

⸻

<p align="center">

PROOF OF ATTEMPT

Document the attempt. Preserve the evidence. Verify the integrity.

</p>
