locals {
  # One Lambda per API route. auth = route needs a signed-in Cognito user.
  functions = {
    list_products    = { handler = "products.list_products", route = "GET /products", auth = false }
    get_product      = { handler = "products.get_product", route = "GET /products/{id}", auth = false }
    create_product   = { handler = "products.create_product", route = "POST /products", auth = true }
    get_cart         = { handler = "cart.get_cart", route = "GET /cart", auth = true }
    add_to_cart      = { handler = "cart.add_to_cart", route = "POST /cart", auth = true }
    remove_from_cart = { handler = "cart.remove_from_cart", route = "DELETE /cart/{productId}", auth = true }
    place_order      = { handler = "orders.place_order", route = "POST /orders", auth = true }
    list_orders      = { handler = "orders.list_orders", route = "GET /orders", auth = true }
  }
}

data "archive_file" "src" {
  type        = "zip"
  source_dir  = "${path.module}/../src"
  output_path = "${path.module}/build/src.zip"
  excludes    = ["__pycache__"]
}

# Log groups are created by Terraform (not by Lambda) so retention is set and they are removed on destroy
resource "aws_cloudwatch_log_group" "fn" {
  for_each          = local.functions
  name              = "/aws/lambda/${var.project}-${each.key}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "fn" {
  for_each         = local.functions
  function_name    = "${var.project}-${each.key}"
  role             = aws_iam_role.lambda.arn
  runtime          = "python3.12"
  handler          = each.value.handler
  filename         = data.archive_file.src.output_path
  source_code_hash = data.archive_file.src.output_base64sha256
  memory_size      = 256
  timeout          = 10

  environment {
    variables = {
      PRODUCTS_TABLE = aws_dynamodb_table.products.name
      CARTS_TABLE    = aws_dynamodb_table.carts.name
      ORDERS_TABLE   = aws_dynamodb_table.orders.name
      LOG_LEVEL      = "INFO"
    }
  }

  depends_on = [aws_cloudwatch_log_group.fn, aws_iam_role_policy.lambda]
}
