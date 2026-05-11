SODIS Chat (Secure offline document Intelligent System)  Application Installer (v1.0.0)
=========================================

This installer script automates the setup and deployment of the SODIS Chat Application (v1.0.0) on RHEL 9.5 systems.
It verifies prerequisites, checks required Docker images, loads them from local .tar files, extracts the application codebase,
and launches the stack using Docker Compose.


1. Prerequisites
----------------
Before running the installer, ensure the following conditions are met:

- Operating System: RHEL 9.5
- Root or sudo privileges
- The following dependencies must be available:
  - NVIDIA GPU driver
  - Docker
  - Docker Compose
  - NVIDIA Container Toolkit

The installer automatically checks for all the above and guides you if anything is missing.




