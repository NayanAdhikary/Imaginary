# Imaginary - Photo Verification System

Imaginary is a comprehensive Photo Verification System designed to manage, upload, and verify participant photos. It consists of a React-based frontend and a Flask (Python) backend.

## Features

- **Participant Photo Uploads**: Users can upload present (selfies) and old/historic photos.
- **Admin Dashboard**: Manage participants, view uploaded photos, and verify identities.
- **Master Admin Capabilities**: Seeded master admin to control other admins and access advanced management settings.
- **Face Recognition / Image Verification**: Backend handles photo validations, checks for EXIF data, and ensures the uploaded files meet the criteria.

## Tech Stack

### Frontend
- **React.js**: Client-side framework for building the UI.
- **Vite/Create React App**: React application tooling.
- **Axios**: API interactions with the backend.

### Backend
- **Python / Flask**: API backend.
- **SQLAlchemy**: ORM for database management.
- **NumPy**: Data processing.
- **Werkzeug**: Security and password hashing.

## Setup Instructions

### 1. Backend Setup
1. Navigate to the `backend` directory:
   ```bash
   cd backend
   ```
2. Install the required Python packages (it is recommended to use a virtual environment):
   ```bash
   pip install -r requirements.txt
   ```
3. Run the Flask application:
   ```bash
   python app.py
   ```
   *Note: This will automatically create the database and seed the default master admin account (`master_admin` / `master123`).*

### 2. Frontend Setup
1. Navigate to the `photo-verification-frontend` directory:
   ```bash
   cd photo-verification-frontend
   ```
2. Install Node dependencies:
   ```bash
   npm install
   ```
3. Start the React development server:
   ```bash
   npm start
   ```

## Default Credentials

A default Master Admin is seeded upon first running the backend:
- **Username**: `master_admin`
- **Password**: `master123`

## Directory Structure

- `/backend`: Contains the Flask server, models, routing, and database logic.
- `/photo-verification-frontend`: Contains the React UI components, CSS styles, and public assets.
