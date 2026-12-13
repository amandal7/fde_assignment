# Kestrel Provisions — Supply Chain Control Tower

A lightweight, read-only operational control tower for Kestrel Provisions (FY27 Q1: April–June 2026), reconciling order line units, active outlets, cold chain excursions, return leakage, and competitor shelf pricing.

## Prerequisites
- Python 3.11+
- Assignment data pack (`kestrel_ops.db` and `bazaarpulse_site/`)

## Quick Start (One Machine, Zero External Keys)

1. **Clone and set up environment:**
   ```bash
   git clone https://github.com
   cd fde_assignment
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Point to the assignment database and BazaarPulse directory:**
   ```bash
   export KESTREL_DB_PATH=/path/to/FDE_Assignment_Pack_Kestrel_v1.1/data/kestrel_ops.db
   export BAZAARPULSE_DIR=/path/to/FDE_Assignment_Pack_Kestrel_v1.1/bazaarpulse_site
   ```

3. **Run tests:**
   ```bash
   pytest -v
   ```

4. **Start the Control Tower:**
   ```bash
   uvicorn app.main:app --port 8000
   ```
   Open `http://127.0.0.1:8000` in your browser.

