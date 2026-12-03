#!/bin/bash
set -e

cd ~/projects/Kufar-Telegram-Notifier

echo "Pulling latest image..."
docker compose -f docker-compose.prod.yaml pull

echo "Restarting container..."
docker compose -f docker-compose.prod.yaml up -d --remove-orphans

echo "Deployment completed!"
docker compose -f docker-compose.prod.yaml ps