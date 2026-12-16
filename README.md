# ShopEase - Serverless E-commerce Backend on AWS

A serverless shopping backend (products, cart, orders) built on **AWS Lambda, API Gateway, DynamoDB, Cognito and CloudWatch**.
The whole stack is defined in **Terraform**, tested with **pytest + Moto**, and checked on every push by a **GitHub Actions** pipeline.
The pipeline deploys the full stack to a local AWS simulator, runs a smoke test, and tears it down again.

![CI](https://github.com/satvigayi/serverless-ecommerce/actions/workflows/ci.yml/badge.svg)

## Architecture

```mermaid
flowchart LR
    U[Client] -->|HTTPS + Cognito ID token| APIGW[API Gateway<br/>HTTP API]
    COG[Cognito User Pool<br/>admin group] -. issues JWT .-> U
    APIGW -->|JWT authorizer| COG
    APIGW --> L1[Lambda<br/>products]
    APIGW --> L2[Lambda<br/>cart]
    APIGW --> L3[Lambda<br/>orders]
    L1 --> P[(DynamoDB<br/>products)]
    L2 --> C[(DynamoDB<br/>carts)]
    L2 --> P
    L3 -->|one transaction| P
    L3 --> C
    L3 --> O[(DynamoDB<br/>orders)]
    L1 & L2 & L3 --> CW[CloudWatch Logs<br/>alarms + dashboard]
    CW --> SNS[SNS alarm topic]
```

## API

| Route | Sign-in | What it does |
|---|---|---|
| `GET /products` | no | List products |
| `GET /products/{id}` | no | One product |
| `POST /products` | admin group | Add a product (`name`, `price_cents`, `stock`) |
| `GET /cart` | yes | Your cart |
| `POST /cart` | yes | Add `productId` x `quantity` (1-99) |
| `DELETE /cart/{productId}` | yes | Remove a product from the cart |
| `POST /orders` | yes | Place an order from the cart |
| `GET /orders` | yes | Your orders, newest first |

## Design choices

- **No overselling.** Placing an order is a single DynamoDB `TransactWriteItems` call. It takes stock only if `stock >= quantity`, writes the order and empties the cart. If any product is short, nothing changes and the API returns `409`.
- **Auth at the edge.** API Gateway's JWT authorizer validates the Cognito token. The Lambdas only read the verified `sub` and `cognito:groups` claims.
- **Least-privilege IAM.** Lambdas may only run the item actions the code uses, on this app's three tables and its own log groups.
- **Observability.**
  - Every request is logged as a structured JSON line: route and status.
  - API access logs are kept.
  - There are 18 CloudWatch alarms: Lambda errors and throttles per function, API 5xx, and p95 latency. They notify an SNS topic.
  - A CloudWatch dashboard shows the main metrics.
- **Cost.** Everything is pay-per-request (Lambda, HTTP API, on-demand DynamoDB), so an idle stack costs close to nothing.
- **Money as integers.** Prices are stored in paise/cents (`price_cents`) to avoid floating-point errors.

## Project layout

```
src/            Lambda code (common.py helpers, products.py, cart.py, orders.py)
tests/          pytest unit tests against Moto's DynamoDB (12 tests)
infra/          Terraform: DynamoDB, Lambda, API Gateway, Cognito, IAM, CloudWatch, SNS
scripts/        smoke_test.py - checks a deployed stack and runs a shopping flow
.github/        CI: lint + tests, terraform validate, deploy to simulator + smoke test
```

## Run it locally (no AWS account needed)

Requires Python 3.12 and Terraform 1.6 or newer.

```bash
pip install -r requirements-dev.txt
pytest -q                                   # unit tests

moto_server -p 5000 &                       # local AWS simulator
cd infra
terraform init
terraform apply -var-file=local.tfvars      # deploys all 72 resources to the simulator
cd ..
python scripts/smoke_test.py                # checks resources + runs a shopping flow
```

Smoke test output:

```
== Infrastructure (endpoint http://localhost:5000)
PASS  3 DynamoDB tables exist
PASS  8 Lambda functions exist
PASS  8 API routes exist
PASS  product list is public
PASS  placing an order needs a Cognito sign-in
PASS  18 CloudWatch alarms exist (found 18)
== Users (Cognito)
PASS  admin user is in the admin group
== Shopping flow
PASS  admin adds a product
PASS  customer cannot add products
PASS  product appears in the list
PASS  customer adds 2 to cart
PASS  order placed, total Rs 1598.00
PASS  stock went down from 3 to 1
PASS  ordering more than stock is refused

ALL PASSED
```

## Deploy to a real AWS account

Leave `local_endpoint` empty and use your AWS credentials:

```bash
cd infra
terraform apply -var="alarm_email=you@example.com"
terraform destroy        # remove everything when done
```

## Limits (honest notes)

- The local simulator cannot run the API Gateway JWT authorizer or execute Lambdas over HTTP. The smoke test therefore calls the handler code directly, passing the user's Cognito `sub` the way the authorizer would. The authorizer itself is configured in Terraform (`infra/apigateway.tf`).
- No payment step. An order is recorded as `PLACED`.
- Terraform state is local. A team setup would use an S3 backend with a DynamoDB lock table.
