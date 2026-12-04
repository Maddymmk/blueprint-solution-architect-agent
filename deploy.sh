#!/bin/bash
# Deploy Blueprint to an OCI VM (Oracle Linux 8) and run it on port 80.
# Usage on the VM after copying the blueprint/ folder:
#   chmod +x deploy.sh && sudo ./deploy.sh
#
# Prereqs on the tenancy side (one-time, via console):
#   1. VCN security list / NSG: allow ingress TCP 80 from 0.0.0.0/0
#   2. Dynamic group containing this instance + policy:
#      Allow dynamic-group <dg-name> to use generative-ai-family in compartment <compartment>
#
# Then judges hit:  http://<public-ip>/

set -e

# --- edit these two lines ---
export OCI_COMPARTMENT_ID="<your-compartment-ocid>"
export OCI_GENAI_MODEL_ID="meta.llama-3.3-70b-instruct"
export OCI_GENAI_ENDPOINT="https://inference.generativeai.us-chicago-1.oci.oraclecloud.com"
# -----------------------------

export AUTH="instance_principal"

# OS firewall (OL8 ships with firewalld blocking everything)
firewall-cmd --permanent --add-port=80/tcp || true
firewall-cmd --reload || true

pip3 install --user fastapi uvicorn oci 2>/dev/null || pip3 install fastapi uvicorn oci

# Run on :80, restart-safe via nohup. For anything longer-lived, convert to systemd.
pkill -f "uvicorn main:app" || true
nohup python3 -m uvicorn main:app --host 0.0.0.0 --port 80 > blueprint.log 2>&1 &

sleep 3
curl -s localhost/health && echo " — Blueprint is live"
