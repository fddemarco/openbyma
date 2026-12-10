<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api, errorMessage, type NotificationChannels, type User } from "@/user/api/client";

const user = ref<User | null>(null);
const channels = ref<NotificationChannels | null>(null);
const chatId = ref("");
const recipients = ref("");
const weekly = ref(true);
const error = ref<string | null>(null);
const saved = ref(false);
const saving = ref(false);

function show(found: User) {
  user.value = found;
  chatId.value = found.telegram_chat_id ?? "";
  recipients.value = found.email_recipients.join(", ");
  weekly.value = found.weekly_summary;
}

onMounted(async () => {
  const [me, available] = await Promise.all([api.GET("/api/me"), api.GET("/api/me/channels")]);
  if (me.data) show(me.data);
  else error.value = errorMessage(me.error);
  channels.value = available.data ?? null;
});

async function save() {
  saving.value = true;
  saved.value = false;
  error.value = null;
  const res = await api.PUT("/api/me/settings", {
    body: {
      telegram_chat_id: chatId.value.trim() || null,
      email_recipients: recipients.value.split(/[,\s]+/).filter(Boolean),
      weekly_summary: weekly.value,
    },
  });
  saving.value = false;
  if (res.data) {
    show(res.data);
    saved.value = true;
  } else error.value = errorMessage(res.error);
}
</script>

<template>
  <div class="max-w-2xl space-y-4">
    <div class="flex flex-wrap items-baseline gap-3">
      <h1 class="text-xl font-semibold">Settings</h1>
      <span v-if="user" class="text-sm text-ink-2">Signed in as {{ user.email }}</span>
    </div>
    <p v-if="error" class="card text-sm text-danger">{{ error }}</p>

    <form v-if="user" class="card space-y-4 text-sm" @submit.prevent="save">
      <label class="block space-y-1">
        <span class="font-medium">Email alerts and the weekly summary to</span>
        <input
          v-model="recipients"
          class="input w-full"
          :placeholder="user.email"
          aria-describedby="recipients-help"
        />
        <span id="recipients-help" class="block text-xs text-ink-2">
          Comma separated. Empty: {{ user.email }}.
          <template v-if="channels && !channels.email">
            The app has no email account set up yet, so nothing is sent by email.
          </template>
        </span>
      </label>

      <label class="flex items-center gap-2">
        <input v-model="weekly" type="checkbox" />
        <span>Email me the weekly summary on Saturdays</span>
      </label>

      <label class="block space-y-1">
        <span class="font-medium">Telegram chat</span>
        <input
          v-model="chatId"
          class="input w-full num"
          placeholder="Your Telegram user id"
          aria-describedby="telegram-help"
        />
        <span id="telegram-help" class="block text-xs text-ink-2">
          Send any message to the app's bot, then ask @userinfobot for your id. Empty: no Telegram.
          <template v-if="channels && !channels.telegram">
            The app has no Telegram bot set up yet.
          </template>
        </span>
      </label>

      <div class="flex items-center gap-3">
        <button class="btn btn-primary" :disabled="saving">Save</button>
        <span v-if="saved" class="text-ink-2" role="status">Saved</span>
      </div>
    </form>
  </div>
</template>
