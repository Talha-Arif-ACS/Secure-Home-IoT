# 🏠 Smart Secure Home IoT System

**An AI-Powered Smart Home Security System Solution**

## 📖 Overview

This project is a comprehensive "Smart Home" ecosystem designed to integrate advanced security logic with automated
access control. The architecture features a distributed system where an **Orange Pi 3 LTS** handles high-level AI
processing and MQTT brokering, while a **Raspberry Pi Pico** manages low-level sensor telemetry and hardware actuation.

The system utilizes computer vision to identify residents and triggers autonomous hardware responses (door locks and
garage gates) based on the security state.

## 🛠️ System Architecture

-   **Processing:** **Orange Pi 3 LTS** (Master) and **Raspberry Pi Pico** (Slave) in a distributed Master-Slave
    configuration.
-   **AI-Powered Security:** Integrated **Face Recognition** and **Number Plate Scanning** for real-time validation of
    authorized users and vehicles.
-   **Communication Stack:**
    -   **MQTT Broker:** Facilitates cross-platform data exchange between local controllers and the ThingSpeak cloud.
    -   **I2C & SPI:** Protocol-based sensor interfacing for environment, light, and ultrasonic modules.
-   **Actuators:** Precision hardware control via **Stepper Motors** for door locks and **Servo Motors** for garage gate
    automation.

## 📂 Repository Structure

```text
src/
    ├── face-detection.py             # AI Face Recognition and Front Door Logic
    ├── numplate-scanning.py          # License Plate Recognition for Garage Access
    └── models/
        └── haarcascade.xml           # Haar Cascade XML for Face Detection

documentation/
    ├── Project-Report.pdf            # Detailed Technical Report and Evaluation
    ├── Hardware-Schematic.png        # Fritzing Circuit Design and Wiring Diagram
    ├── dashboard-environmental-map.png # ThingSpeak Environmental Telemetry Dashboard
    ├── dashboard-security-status.png # Security Access Logs and Recognition Status
    └── dashboard-ultrasonic-telemetry.png # Proximity and Ultrasonic Telemetry

```

## 🔍 Key Functional Features

-   **Real-time AI Validation:** Uses high-performance computer vision to classify "Authorized Person" vs. "Intruder"
    instantly using the Orange Pi's processing power.
-   **Distributed Telemetry:** Task delegation ensures the Raspberry Pi Pico monitors ultrasonic and environmental data
    (BME280/BH1750) via I2C/SPI without interrupting AI processing.
-   **Adaptive Access Control:** Automatically triggers the ULN2003-driven stepper motor to rotate 180 degrees to unlock
    the door when an authorized face is matched.
-   **Cloud Monitoring:** Publishes all sensor data (Temperature, Pressure, Light, and Distance) to a ThingSpeak
    dashboard via MQTT for remote home status updates.

## 📺 Project Demo

Watch the system in action here: [YouTube Video Demo](https://youtu.be/pvMutDXIkQE)

---

_Developed for my IoT Essentials course @ Thomas More University of Applied Sciences._

---
