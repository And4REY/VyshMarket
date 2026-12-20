import json
import logging
import time

import pika

from payments.db import Database

REQUESTS_QUEUE = "payment_requests"
RESULTS_QUEUE = "payment_results"

log = logging.getLogger("payments.worker")


def send_outbox(db: Database, channel) -> None:
    for message in db.unsent_messages():
        channel.basic_publish(
            exchange="",
            routing_key=RESULTS_QUEUE,
            body=json.dumps(message["payload"]),
            properties=pika.BasicProperties(
                message_id=message["message_id"],
                content_type="application/json",
                delivery_mode=pika.DeliveryMode.Persistent,
            ),
            mandatory=True,
        )
        db.mark_sent(message["id"])


def run_worker(db: Database, rabbitmq_url: str) -> None:
    def on_request(channel, method, properties, body) -> None:
        db.save_to_inbox(properties.message_id, json.loads(body))
        channel.basic_ack(delivery_tag=method.delivery_tag)

    while True:
        try:
            connection = pika.BlockingConnection(pika.URLParameters(rabbitmq_url))
            channel = connection.channel()
            channel.queue_declare(queue=REQUESTS_QUEUE, durable=True)
            channel.queue_declare(queue=RESULTS_QUEUE, durable=True)
            channel.confirm_delivery()
            channel.basic_qos(prefetch_count=10)
            channel.basic_consume(queue=REQUESTS_QUEUE, on_message_callback=on_request)
            log.info("Подключились к RabbitMQ")
            while True:
                connection.process_data_events(time_limit=1)
                while db.process_next_inbox():
                    pass
                send_outbox(db, channel)
        except Exception as error:
            log.warning("Воркер: %r, переподключаемся через 2 секунды", error)
            time.sleep(2)
