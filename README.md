# YOMIX Telegram Bot

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/FX-SIF4T/YOMIX-SOURCE)

এই bot Docker দিয়ে Render Free Web Service হিসেবে deploy হয়। Telegram-এ শুধু নির্ধারিত admin `/update` ও `/status` চালাতে পারবেন। Market প্রতি ৩ দিনে update হয়; `/health` হলো Render ও UptimeRobot-এর check endpoint।

## Project files

```text
yomix-bot/
├── yomix-bot.py
├── requirements.txt
├── Dockerfile
├── render.yaml
└── README.md
```

Repo root-এর `render.yaml`-ও একই Blueprint রাখে, কারণ Render-এর Deploy button repo root-এর Blueprint পড়ে। Docker build context repo root, কিন্তু image-এ শুধু bot, builder scripts এবং curated configuration কপি হয়।

## একবারের setup

1. Telegram-এ `@BotFather` দিয়ে bot তৈরি করে token নাও। নিজের numeric Telegram user ID-ও জেনে রাখো। এগুলো কাউকে chat-এ পাঠিও না।
2. GitHub-এ একটি নতুন **fine-grained personal access token** বানাও। Resource owner `FX-SIF4T`, repository শুধু `YOMIX-EXTENSIONS`, permission `Contents: Read and write` দাও। আগে chat-এ দেওয়া কোনো পুরোনো broad token ব্যবহার কোরো না।
3. Render-এ GitHub App-কে private `YOMIX-SOURCE` repository-তে access দাও। তারপর উপরের **Deploy to Render** button চাপো; Render-এ sign in করে Blueprint deployment approve করো.
4. Render secrets form-এ `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ADMIN_ID`, `YOMIX_GITHUB_TOKEN` বসাও. GitHub token শুধু Render secret field-এ paste করো; source code, Dockerfile, GitHub issue, Telegram message—কোনোটাতেই রেখো না.
5. Deploy শেষ হলে Render service URL নাও. UptimeRobot-এ HTTP monitor তৈরি করে `https://YOUR-SERVICE.onrender.com/health` দাও, interval 5 minutes রাখো.
6. Telegram bot-এ `/start`, `/status`, তারপর `/update` পাঠিয়ে test করো. Public `extensions/index.json`-এর `generated` সময় বদলেছে কি না দেখো.

## মনে রাখবে

Deploy button service তৈরি করার shortcut; credentials নিরাপদে যোগ করার ধাপ বাদ দেয় না। Render manifest-এ `autoDeployTrigger: off` আছে, তাই পরের code change push করলে Render Dashboard থেকে manual deploy করতে হবে।

UptimeRobot-এর 5-minute ping সাধারণত Render Free-এর 15-minute idle spin-down ঠেকায়, কিন্তু Render restart বা 24/7 uptime নিশ্চিত করে না। Restart-এর পর bot public index-এর `generated` সময় দেখে তিন দিনের বেশি overdue হলে catch-up update চালায়। Free service hours একই Render workspace-এর অন্য service-এর সঙ্গেও ভাগ হয়।

GitHub token শুধু `YOMIX-EXTENSIONS`-এ publish করতে ব্যবহৃত হয়। Render-এর GitHub App আলাদাভাবে private source repo পড়ে। কোনো token প্রকাশ হয়ে গেলে সঙ্গে সঙ্গে revoke করে নতুন scoped token দাও।
