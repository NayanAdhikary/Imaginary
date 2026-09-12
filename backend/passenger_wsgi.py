import os
import sys

# Set up the application directory
sys.path.insert(0, os.path.dirname(__file__))

# Import the create_app factory from your app.py
from app import create_app

# Create the application instance
application = create_app()

# Passenger will automatically look for the 'application' callable.
