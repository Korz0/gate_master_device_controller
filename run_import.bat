@echo off
cd C:\gate_master_device_controller
call venv\Scripts\activate
python import_linear_csv.py
pause