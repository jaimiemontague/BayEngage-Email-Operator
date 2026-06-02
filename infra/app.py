#!/usr/bin/env python3
"""CDK entry point for the DSP Email System Map stack."""
import os

import aws_cdk as cdk

from dsp_email_map.dsp_email_map_stack import DspEmailMapStack

app = cdk.App()

DspEmailMapStack(
    app,
    "DspEmailMapStack",
    env=cdk.Environment(
        account=os.environ.get("CDK_DEFAULT_ACCOUNT"),
        region=os.environ.get("CDK_DEFAULT_REGION", "us-east-1"),
    ),
)

app.synth()
