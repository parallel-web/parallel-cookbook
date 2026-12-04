# Web Search with Amazon SageMaker

Answer a question with a model already deployed on Amazon SageMaker AI and cite sources from Parallel Search.

## What it shows

- Search the web from a Python application and pass retrieved excerpts to SageMaker for synthesis.
- Resolve citation IDs to the original Search URLs before displaying the answer.

## Architecture

The Python app sends a search request to Parallel, assigns an ID to each source, and sends the question and excerpts to SageMaker Runtime. The app checks the model's citation IDs and prints the corresponding links. The inference container can stay network-isolated. The app needs outbound HTTPS to Parallel and access to SageMaker Runtime.

## Quick Start

You'll need Python 3.10+, [uv](https://docs.astral.sh/uv/), a [Parallel API key](https://platform.parallel.ai), and an existing SageMaker real-time endpoint that accepts Chat Completions JSON through `InvokeEndpoint`. The AWS vLLM container documents this interface. Use the model name configured by the serving container. For an endpoint with inference components, also supply `--inference-component` with the component name. Your AWS credentials need `sagemaker:InvokeEndpoint` on the endpoint in its region. [AWS container example](https://aws.github.io/deep-learning-containers/vllm/deployment/sagemaker/) · [InvokeEndpoint API](https://docs.aws.amazon.com/sagemaker/latest/APIReference/API_runtime_InvokeEndpoint.html)

From this directory, set your usual AWS credentials and region, then export `PARALLEL_API_KEY` through your environment or secret manager. `.env.example` lists the variables. Set `AWS_PROFILE` if you use a named local profile.

```bash
export AWS_DEFAULT_REGION=us-west-2  # Use the endpoint's region.

uv run --locked python grounded_search.py \
  --endpoint YOUR_ENDPOINT \
  --model YOUR_SERVED_MODEL \
  --query 'site:aws.amazon.com SageMaker JumpStart network isolation' \
  --query 'site:docs.aws.amazon.com SageMaker internet free mode' \
  'What does network isolation change for a SageMaker inference container?'
```

Expect a short answer with markers such as `[S1]` and a `Sources` section. Open a cited URL and compare the answer with the page. If your key was issued for the **Parallel Search API** listing on AWS Marketplace, add `--aws-marketplace` to use the AWS Search endpoint. [Marketplace setup](https://docs.parallel.ai/integrations/aws-marketplace)

The script uses an existing endpoint. If you separately provisioned an endpoint for a test run, follow AWS's cleanup instructions when you're done. [Delete endpoints and resources](https://docs.aws.amazon.com/sagemaker/latest/dg/realtime-endpoints-delete-resources.html)

## How it works

Give Parallel an objective and short keyword queries specific to the question. The example uses up to five results and two short excerpts per source to bound the context. SageMaker receives the excerpts and IDs, and Python resolves those IDs to the original URLs in first-cited order. Missing or unknown citations result in an error. The check verifies citation provenance. Read the source to verify that it supports the claim.

The tests exercise the Search request, the SageMaker request and response formats, and the citation checks without cloud credentials. To verify your hosted configuration, run the quick start against your own endpoint and check that it returns a cited answer.

```bash
uv run --locked python -m unittest discover -v
```

## License

MIT. See [LICENSE](LICENSE).
