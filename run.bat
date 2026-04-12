@echo off
cd C:\gate_master_device_controller
call venv\Scripts\activate
python -m backend.app
pause