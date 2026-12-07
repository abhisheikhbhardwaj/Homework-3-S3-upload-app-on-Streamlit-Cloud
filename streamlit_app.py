import os
import time
from datetime import datetime

import boto3
import streamlit as st
from botocore.exceptions import BotoCoreError, ClientError

# Estimated price per request in USD (S3 Standard in eu-west-1):
# - PUT, COPY, POST, LIST requests: $0.005 per 1,000 requests
# - DELETE requests: $0.00 (free)
PRICES = {
    "list_buckets": 0.005 / 1000,
    "put_object": 0.005 / 1000,
    "list_objects_v2": 0.005 / 1000,
    "delete_object": 0.0,
}

# Persist "Under the hood" events across Streamlit reruns (such as after st.rerun())
if "under_the_hood" not in st.session_state:
    st.session_state.under_the_hood = []


def log_aws_call(service: str, event: str, response: dict, latency_ms: float) -> None:
    request_id = response.get("ResponseMetadata", {}).get("RequestId", "N/A")
    est_cost = PRICES.get(event, 0.0)
    st.session_state.under_the_hood.append(
        {
            "Time": datetime.now(),
            "Service": service,
            "Event": event,
            "Comment": f"request ID {request_id}, {latency_ms:.0f} ms, ~${est_cost:.6f}",
        }
    )


def display_under_the_hood() -> None:
    with st.expander("Under the hood", expanded=True):
        st.dataframe(st.session_state.under_the_hood, hide_index=True, use_container_width=True)


st.set_page_config(page_title="S3 File Manager", page_icon="🪣")
st.title("🪣 S3 File Manager")

# Stop with an error if an environment variable is missing
required = [
    "APP_USERNAME",
    "APP_PASSWORD",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_DEFAULT_REGION",
]
missing = [name for name in required if not os.environ.get(name)]
if missing:
    st.error(f"Missing environment variables: {', '.join(missing)}")
    st.stop()

# Log in with the username and password from the environment variables
username = st.text_input("Username")
password = st.text_input("Password", type="password")
if username != os.environ["APP_USERNAME"] or password != os.environ["APP_PASSWORD"]:
    st.stop()

# boto3 reads AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY and AWS_DEFAULT_REGION from the environment
s3 = boto3.client("s3")

# 1. Pick a bucket via dropdown
try:
    start = time.perf_counter()
    buckets_response = s3.list_buckets()
    latency_ms = (time.perf_counter() - start) * 1000
    log_aws_call("s3", "list_buckets", buckets_response, latency_ms)
except (ClientError, BotoCoreError) as e:
    st.error(f"Could not list the buckets: {e}")
    display_under_the_hood()
    st.stop()

bucket_names = [bucket["Name"] for bucket in buckets_response.get("Buckets", [])]
if not bucket_names:
    st.warning("No S3 buckets found.")
    display_under_the_hood()
    st.stop()

selected_bucket = st.selectbox("Select a bucket", bucket_names)

# 2. Upload a file
st.subheader("Upload a file")
uploaded_file = st.file_uploader("Choose a file")
if st.button("Upload", disabled=uploaded_file is None):
    if uploaded_file is not None:
        try:
            start = time.perf_counter()
            put_response = s3.put_object(
                Bucket=selected_bucket,
                Key=uploaded_file.name,
                Body=uploaded_file.getvalue(),
            )
            latency_ms = (time.perf_counter() - start) * 1000
            log_aws_call("s3", "put_object", put_response, latency_ms)
            st.success(f"Uploaded `{uploaded_file.name}` to `{selected_bucket}`.")
        except (ClientError, BotoCoreError) as e:
            st.error(f"Could not upload `{uploaded_file.name}`: {e}")

# 3. List the files in the selected bucket
st.subheader(f"Files in `{selected_bucket}`")
contents = []
try:
    start = time.perf_counter()
    list_response = s3.list_objects_v2(Bucket=selected_bucket)
    latency_ms = (time.perf_counter() - start) * 1000
    log_aws_call("s3", "list_objects_v2", list_response, latency_ms)
    contents = list_response.get("Contents", [])
except (ClientError, BotoCoreError) as e:
    st.error(f"Could not list objects in `{selected_bucket}`: {e}")

if not contents:
    st.info("This bucket is empty.")
else:
    st.dataframe(
        [
            {
                "Name": item["Key"],
                "Size (bytes)": item["Size"],
                "Last Modified": item["LastModified"],
            }
            for item in contents
        ],
        hide_index=True,
        use_container_width=True,
        column_config={
            "Last Modified": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm:ss")
        },
    )

    # 4. Delete a file
    st.subheader("Delete a file")
    file_names = [item["Key"] for item in contents]
    file_to_delete = st.selectbox("Select a file to delete", file_names)
    if st.button("Delete"):
        try:
            start = time.perf_counter()
            delete_response = s3.delete_object(Bucket=selected_bucket, Key=file_to_delete)
            latency_ms = (time.perf_counter() - start) * 1000
            log_aws_call("s3", "delete_object", delete_response, latency_ms)
            st.success(f"Deleted `{file_to_delete}` from `{selected_bucket}`.")
            st.rerun()
        except (ClientError, BotoCoreError) as e:
            st.error(f"Could not delete `{file_to_delete}`: {e}")

display_under_the_hood()