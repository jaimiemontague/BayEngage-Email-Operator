"""CDK stack for the DSP Email System Map hosted app.

Provisions (all pay-per-use, no always-on infra):
  * DynamoDB table (on-demand)            -- shared state
  * Lambda (Python) + Function URL (CORS) -- the API
  * Private S3 bucket                      -- the static frontend
  * CloudFront distribution (OAC)          -- HTTPS in front of the private bucket
  * BucketDeployment                       -- uploads web/ + a generated config.json,
                                              then invalidates the CloudFront cache

One `cdk deploy` stands everything up and prints the CloudFront URL.
"""

import os

from aws_cdk import (
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
)
from aws_cdk import aws_cloudfront as cloudfront
from aws_cdk import aws_cloudfront_origins as origins
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_deployment as s3deploy
from constructs import Construct

# Path to the frontend folder (../web relative to the infra app).
WEB_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "web")
LAMBDA_DIR = os.path.join(os.path.dirname(__file__), "..", "lambda")


class DspEmailMapStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # --- DynamoDB: one item per email + meta items ------------------- #
        table = dynamodb.Table(
            self,
            "Table",
            table_name="dsp-email-map",
            partition_key=dynamodb.Attribute(
                name="docId", type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(
                name="itemId", type=dynamodb.AttributeType.STRING
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            # Keep the data if the stack is ever torn down (no accidental loss).
            removal_policy=RemovalPolicy.RETAIN,
        )

        # --- Lambda API -------------------------------------------------- #
        api_fn = lambda_.Function(
            self,
            "ApiFn",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="handler.handler",
            code=lambda_.Code.from_asset(LAMBDA_DIR),
            timeout=Duration.seconds(10),
            memory_size=128,
            environment={
                "TABLE_NAME": table.table_name,
                "DOC_ID": "default",
                # APP_PASSPHRASE intentionally unset -> open access by default.
                # To lock down later: set this env var (no frontend redeploy needed).
            },
        )
        table.grant_read_write_data(api_fn)

        fn_url = api_fn.add_function_url(
            auth_type=lambda_.FunctionUrlAuthType.NONE,
            cors=lambda_.FunctionUrlCorsOptions(
                allowed_origins=["*"],
                allowed_methods=[lambda_.HttpMethod.ALL],
                allowed_headers=["*"],
                max_age=Duration.days(1),
            ),
        )

        # --- Private S3 bucket for the frontend -------------------------- #
        site_bucket = s3.Bucket(
            self,
            "SiteBucket",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            # The valuable data lives in DynamoDB (retained); the bucket only
            # holds the static site, so it's safe to clean up on destroy.
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        # --- CloudFront in front of the private bucket (OAC) ------------- #
        distribution = cloudfront.Distribution(
            self,
            "Distribution",
            default_root_object="index.html",
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(site_bucket),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cloudfront.CachePolicy.CACHING_OPTIMIZED,
            ),
            comment="DSP Email System Map",
        )

        # --- Deploy frontend + inject the API URL via config.json -------- #
        # config.json is generated at deploy time with the live Function URL,
        # so the frontend has no hardcoded backend address.
        s3deploy.BucketDeployment(
            self,
            "DeployWeb",
            sources=[
                s3deploy.Source.asset(WEB_DIR),
                s3deploy.Source.json_data("config.json", {"apiBase": fn_url.url}),
            ],
            destination_bucket=site_bucket,
            distribution=distribution,
            distribution_paths=["/*"],  # invalidate the CloudFront cache on each deploy
        )

        # --- Outputs ----------------------------------------------------- #
        CfnOutput(
            self,
            "AppUrl",
            value=f"https://{distribution.distribution_domain_name}",
            description="Open this in your browser — the hosted app.",
        )
        CfnOutput(
            self,
            "ApiUrl",
            value=fn_url.url,
            description="Lambda Function URL (the backend API).",
        )
        CfnOutput(
            self,
            "TableName",
            value=table.table_name,
            description="DynamoDB table holding the shared content.",
        )
