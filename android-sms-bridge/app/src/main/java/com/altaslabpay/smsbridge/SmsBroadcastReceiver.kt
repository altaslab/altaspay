package com.altaslabpay.smsbridge

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.provider.Telephony

class SmsBroadcastReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Telephony.Sms.Intents.SMS_RECEIVED_ACTION) return
        if (!BridgePrefs.isBridgeActive(context)) return

        val messages = Telephony.Sms.Intents.getMessagesFromIntent(intent)
        if (messages.isNullOrEmpty()) return

        val pendingResult = goAsync()
        try {
            val grouped = linkedMapOf<String, StringBuilder>()
            for (sms in messages) {
                val sender = sms.displayOriginatingAddress ?: sms.originatingAddress ?: "UNKNOWN"
                grouped.getOrPut(sender) { StringBuilder() }.append(sms.displayMessageBody ?: "")
            }

            for ((sender, bodyBuilder) in grouped) {
                val fullBody = bodyBuilder.toString().trim()
                if (fullBody.isEmpty()) continue

                if (BridgePrefs.shouldForwardSms(context, sender, fullBody)) {
                    if (BridgePrefs.claimUniquePaymentFingerprint(fullBody)) {
                        BridgePrefs.appendLog(context, "📩 Payment SMS detected from $sender")
                        WebhookDispatcher.postSmsAsync(context, sender, fullBody, queueOnFail = true)
                    }
                }
            }
        } finally {
            pendingResult.finish()
        }
    }
}
