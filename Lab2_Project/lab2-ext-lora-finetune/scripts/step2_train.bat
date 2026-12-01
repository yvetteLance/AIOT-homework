@echo off
chcp 65001 >nul
cd /d "%~dp0.."
call conda activate lab2-ext

if not exist "data\public_chat.jsonl" (
    python scripts\prepare_public_data.py
)

if "%1"=="--unsloth" (
    python scripts\train_lora_peft.py --epochs 2 --lr 2e-4 --unsloth
) else (
    python scripts\train_lora_peft.py --epochs 2 --lr 2e-4
)
pause
