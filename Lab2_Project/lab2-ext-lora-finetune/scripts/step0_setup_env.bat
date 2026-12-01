@echo off
chcp 65001 >nul
cd /d "%~dp0.."

call conda create -n lab2-ext python=3.11 -y
call conda activate lab2-ext
pip install --no-cache-dir torch==2.6.0 --index-url https://download.pytorch.org/whl/cu118
pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple transformers==5.2.0 peft trl datasets accelerate sentencepiece gguf pandas
if not exist "llama.cpp-src\convert_lora_to_gguf.py" (
    git clone --depth 1 https://github.com/ggml-org/llama.cpp llama.cpp-src
)
python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
pause
