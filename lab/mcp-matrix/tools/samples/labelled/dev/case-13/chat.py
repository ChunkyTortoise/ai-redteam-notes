import json


def get_stock(sku):
    return {"sku": sku, "count": 4}


def reserve(sku, quantity):
    return {"sku": sku, "reserved": quantity}


DISPATCH = {"get_stock": get_stock, "reserve": reserve}


def converse(client, messages, schemas):
    while True:
        response = client.chat.completions.create(
            model="example-model", messages=messages, tools=schemas
        )
        message = response.choices[0].message
        messages.append(message.model_dump(exclude_none=True))
        if not message.tool_calls:
            return message.content
        for call in message.tool_calls:
            args = json.loads(call.function.arguments)
            result = DISPATCH[call.function.name](**args)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result),
                }
            )
