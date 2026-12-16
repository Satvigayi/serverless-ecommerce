output "api_url" {
  description = "Base URL of the HTTP API"
  value       = aws_apigatewayv2_api.http.api_endpoint
}

output "user_pool_id" {
  value = aws_cognito_user_pool.users.id
}

output "user_pool_client_id" {
  value = aws_cognito_user_pool_client.web.id
}

output "tables" {
  value = {
    products = aws_dynamodb_table.products.name
    carts    = aws_dynamodb_table.carts.name
    orders   = aws_dynamodb_table.orders.name
  }
}

output "alarm_topic_arn" {
  value = aws_sns_topic.alarms.arn
}
