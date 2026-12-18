# Add web search to Amazon Bedrock with Parallel and AWS Lambda

Ask Amazon Bedrock to find the AWS guide to server-side tools, then check that the link it picked came from a real Parallel search.

Bedrock calls the [Lambda function](src/lambda_function.py) as an MCP tool. Lambda reads your key from Secrets Manager and sends the query and objective to the [Parallel Search API](https://docs.parallel.ai/api-reference/search/web). By default, it uses `fast` mode and returns up to three sources, each with a title, URL and short excerpt. The client gets the tool output and the answer in the same response when the model finishes in one turn.

Use public topics only. Anyone who can invoke the function can spend your Parallel credits. You pay for Bedrock inference, AWS resources such as Lambda and Secrets Manager, and [Parallel searches](https://docs.parallel.ai/getting-started/pricing).

## Setup

Use Python 3.13, AWS CLI v2, AWS SAM CLI and a development account in US East (Ohio). Check that the stack and function name `parallel-search-demo` and the secret name `parallel-search-demo/parallel-key` are free. Use a model with server-side Lambda tool support on the Bedrock Responses API in this Region. You need `bedrock-mantle:CreateInference` and permission to invoke Lambda.

Check the [AWS model card](https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html) for server-side tool calling and the `bedrock-mantle` path under **Programmatic Access**. This recipe uses Mantle because [custom Lambda tools require it](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-responses-api.html). The two commands below use different paths.

Start in the repository root. Use one Bash or Zsh session. If you use a named profile, export `AWS_PROFILE` first. The requirements include the CRT dependency for `aws login`. The unit tests run offline with sample data.

```sh
cd python-recipes/parallel-bedrock-search
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export AWS_REGION=us-east-2 AWS_DEFAULT_REGION=us-east-2
aws sts get-caller-identity
python -B -m unittest -v
sam validate --lint
```

## Deploy

Confirm the account and role above before continuing. You need CloudFormation and S3 permissions for SAM and access to create the Lambda function, secret, log group and IAM role and pass the role to Lambda.

```sh
sam deploy --template-file template.yaml --resolve-s3 \
  --stack-name parallel-search-demo --capabilities CAPABILITY_IAM \
  --region us-east-2
```

Wait for CREATE_COMPLETE. CAPABILITY_IAM acknowledges role creation but grants no permissions. If SearchRole fails, check the full CloudFormation event. A tagging error can contain an iam:CreateRole denial. Ask your administrator to confirm role creation, policy attachment and iam:PassRole for the new role. If the stack reaches ROLLBACK_COMPLETE, delete your failed demo stack with the cleanup command before retrying.

## Store a dedicated Parallel key

After the stack succeeds, create a key just for this demo in [Parallel Platform](https://platform.parallel.ai). You need `secretsmanager:PutSecretValue`. Anyone with direct read access to the secret can retrieve the key.

For separate spend alerts, put the key in a dedicated app and ask an organization admin to set a monthly limit for that app in Settings. [Standard limits send email alerts](https://docs.parallel.ai/resources/faqs) and requests can continue past the threshold.

```sh
python - <<'PY'
from getpass import getpass
import boto3
key = getpass("Parallel API key: ").strip()
if not key:
    raise ValueError("Empty key")
boto3.client("secretsmanager").put_secret_value(
    SecretId="parallel-search-demo/parallel-key", SecretString=key)
PY
```

## Check discovery

You need lambda:GetFunctionConfiguration and lambda:InvokeFunction. Confirm that result.tools contains parallel_search.

```sh
export FUNCTION_ARN=$(aws lambda get-function-configuration \
  --function-name parallel-search-demo --query FunctionArn --output text)
aws lambda invoke --function-name "$FUNCTION_ARN" \
  --cli-binary-format raw-in-base64-out \
  --payload '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' tools.json
python -m json.tool tools.json
```

## Run the search

Run `python ask.py` and enter a model ID at the prompt. We tested the single request with [`openai.gpt-5.6-sol`](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-openai-gpt-56-sol.html) on `/openai/v1/responses`.

Look for a search ID, a source count and a verified URL. We got three results and [Server-side tool use](https://docs.aws.amazon.com/bedrock/latest/userguide/tool-use-server-side.html). Open the link and check that it describes how Bedrock invokes Lambda. The script checks exact URL membership. You still need to judge relevance.

## Try the fallback

Run `python ask.py --fallback` and enter a compatible model ID. We tested [`openai.gpt-oss-120b`](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-openai-gpt-oss-120b.html) on `/v1/responses`.

If the search returns results but the answer is empty, you'll see `Selecting a URL without tools`. The second request sends the topic, titles and URLs without tools, so it can't run another Parallel search. Both requests can incur charges. A URL outside the original results fails the check in either mode.

Try another question with `python ask.py --fallback --topic "AWS What's New announcement for Amazon Bedrock AgentCore general availability"`. Check the headline and publication date.

## Customize the search (optional)

To give Bedrock more sources to choose from, redeploy the same stack with up to 10 results in `advanced` mode. Rerun the search and check the source count.

```sh
sam deploy --template-file template.yaml --resolve-s3 \
  --stack-name parallel-search-demo --capabilities CAPABILITY_IAM \
  --region us-east-2 --parameter-overrides SearchMode=advanced MaxResults=10
```

- [`SearchMode`](https://docs.parallel.ai/search/modes) accepts `turbo`, `fast` (default), `basic` or `advanced`. Changing modes can affect latency and price.
- [`MaxResults`](https://docs.parallel.ai/search/advanced-search-settings) accepts whole numbers from 1 to 20 (default 3). Parallel may return fewer sources. Lambda sends up to 1,200 characters of excerpt text per source, so more results can increase Bedrock token usage.

Check the page Bedrock picks. In one run with 10 results, it chose the Lambda guide for Agents. We got the server-side tools guide by adding `--topic "Server-side tool use in the Amazon Bedrock User Guide, specifically the page titled Server-side tool use"` to the command.

These settings apply to every call to the function. To restore the defaults, redeploy with `--parameter-overrides SearchMode=fast MaxResults=3`.

## Troubleshooting

- **401 or 403**. Check the signed-in account, Region, inference permissions and model access. A catalog listing alone doesn't guarantee access. Try the fallback if your account supports that model.
- **404 or unsupported route**. Check which Responses path your model supports. Both modes sign requests for `bedrock` and use the regional Bedrock Mantle host.
- **Discovery works but search fails**. Discovery skips the secret. Check that the secret has a current version containing the raw key and the execution role can read it from this function. A Search HTTP 401 means you should check the Parallel key. For a timeout, check outbound HTTPS access.
- **No final URL**. Try the fallback. If the exact match fails, inspect `repr(answer)` and `urls` locally for Markdown or a changed URL.

## Clean up

Delete the demo stack and revoke the key at https://platform.parallel.ai.

```sh
sam delete --stack-name parallel-search-demo --region us-east-2
```

SAM can leave its deployment bucket and old S3 object versions behind. Check for shared use before removing any deployment artifacts.
