source /opt/python-venv/bachelorthesis/bin/activate.fish

set DNSEXP ../experiments/dns/*
set HTTPEXP ../experiments/http/*
set JVMEXP ../experiments/jvm/*
set NETWORKEXP ../experiments/network/*
set STRESSEXP ../experiments/stress/*
set TIMEEXP ../experiments/time/*

python apply-test-revert.py --manifests $DNSEXP $HTTPEXP $JVMEXP $NETWORKEXP $STRESSEXP $TIMEEXP --test-script ./auto_experiment.py --stabilize-seconds 10
