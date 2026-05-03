#  Deployment Window

*"why automate things when you can bring 10 people to press a button"*

 Deployment Window is a unified dashboard built with FastAPI that aggregates deployment metrics across Bitbucket, Jenkins, and ArgoCD. It provides an at-a-glance view of Pull Request statuses, associated Jenkins build pipelines (via Blue Ocean), and the resulting application health in ArgoCD. It also supports actions like merging PRs directly from the UI.

## Features

- **Bitbucket Integration**: Track pull requests, view PR state (Open/Merged), source and destination branches, and commit hashes.
- **Jenkins Integration**: Monitor related build pipelines, current stage progress, and build status. Links directly to the Blue Ocean view.
- **ArgoCD Integration**: Verify Kubernetes deployment health, synchronization status, and match pod revisions against source commits.
- **Merge Actions**: Provides quick actions to merge PRs directly from the unified dashboard interface. 
- **Modern UI**: Tailored with HTML, JavaScript, and Tailwind CSS for a seamless user experience.

## Screenshots

![Screenshot 1](imgs/Screenshot%202026-02-23%20162618.png)
![Screenshot 2](imgs/Screenshot%202026-02-23%20170808.png)
![Screenshot 3](imgs/Screenshot%202026-02-24%20202140.png)
![Screenshot 4](imgs/Screenshot%202026-02-24%20202200.png)
![Screenshot 5](imgs/Screenshot%202026-02-24%20202216.png)
![Screenshot 6](imgs/Screenshot%202026-02-24%20202232.png)
![Screenshot 7](imgs/Screenshot%202026-02-24%20202314.png)

## Prerequisites

- Python 3.9+ (if running locally without Docker)
- Docker and Docker Compose (recommended) 

## Installation and Running locally

### 1. Clone the repository and setup the Environment

```bash
git clone <repository-url>
cd automate-stupid-things

# Create a copy of the example environment file
cp .env.example .env
```

### 2. Configure Environment Variables

Edit the `.env` file with your credentials and base URLs. Key variables include:

- `BITBUCKET_USER` and `BITBUCKET_PASS`
- `BITBUCKET_BASE` (e.g., https://bitbucket.org/)
- `JENKINS_BASE`, `JENKINS_USER`, `JENKINS_PASS`
- `ARGOCD_SERVER`, `ARGOCD_TOKEN`

### 3. Running with Docker Compose (Recommended)

The easiest way to get the application running alongside its dependencies is by using Docker Compose.


.```bash
docker-compose up -d --build
```
The application will be accessible at `http://localhost:8080`.

### 4. Running locally with Python

If you prefer to run the application directly using your local Python installation:

```bash
# Create and activate a Virtual Environment
python3 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Start the application using Uvicorn
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```
The application will be accessible at `http://localhost:8080`.

## Architecture & Tech Stack

- **Backend Context:** Python 3.9, FastAPI, Uvicorn 
- **Frontend Template:** Jinja2
- **Styling:** Tailwind CSS, custom Outfit fonts.
- **Containerization:** Docker & Docker Compose
