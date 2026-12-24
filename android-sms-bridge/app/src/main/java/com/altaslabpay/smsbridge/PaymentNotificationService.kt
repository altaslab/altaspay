package com.altaslabpay.smsbridge

import android.Manifest
import android.app.Notification
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import androidx.core.content.ContextCompat

/**
 * 0-Second Screen-Off Payment Capture Service (Android 12–15 / Vivo / Xiaomi / Samsung).
 * Bound 24/7 by Android system_server; captures both Notification banners and immediate SMS Inbox fallback
 * when lock-screen redacts sensitive text.
 */
class PaymentNotificationService : NotificationListenerService() {
    private val mainHandler = Handler(Looper.getMainLooper())

    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        if (sbn == null || !BridgePrefs.isBridgeActive(this)) return
        if (sbn.packageName == packageName) return

        val extras = sbn.notification?.extras ?: return
        val title = (extras.getCharSequence(Notification.EXTRA_TITLE) ?: "").toString().trim()
        val bigText = (extras.getCharSequence(Notification.EXTRA_BIG_TEXT) ?: "").toString().trim()
        val subText = (extras.getCharSequence(Notification.EXTRA_TEXT) ?: "").toString().trim()
        val candidateBody = if (bigText.length >= subText.length) bigText else subText

        if (candidateBody.isNotEmpty() && BridgePrefs.shouldForwardSms(this, title, candidateBody)) {
            if (BridgePrefs.claimUniquePaymentFingerprint(candidateBody)) {
                BridgePrefs.appendLog(this, "⚡ 0s Notification captured from $title")
                WebhookDispatcher.postSmsAsync(this, title.ifBlank { "MFS" }, candidateBody, queueOnFail = true)
                return
            }
        }

        // Lock-screen redacted SMS fallback: scan latest SMS inbox entries at 0ms and 900ms
        scanRecentInboxSms()
        mainHandler.postDelayed({ scanRecentInboxSms() }, 900L)
    }

    private fun scanRecentInboxSms() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.READ_SMS) != PackageManager.PERMISSION_GRANTED) {
            return
        }
        try {
            val cutoff = System.currentTimeMillis() - 45_000L
            contentResolver.query(
                Uri.parse("content://sms/inbox"),
                arrayOf("address", "body", "date"),
                "date >= ?",
                arrayOf(cutoff.toString()),
                "date DESC"
            )?.use { cur ->
                var checked = 0
                while (cur.moveToNext() && checked < 6) {
                    checked++
                    val sender = cur.getString(0) ?: "MFS"
                    val body = cur.getString(1) ?: ""
                    if (body.isNotBlank() && BridgePrefs.shouldForwardSms(this, sender, body)) {
                        if (BridgePrefs.claimUniquePaymentFingerprint(body)) {
                            BridgePrefs.appendLog(this, "⚡ Screen-off Inbox SMS captured from $sender")
                            WebhookDispatcher.postSmsAsync(this, sender, body, queueOnFail = true)
                        }
                    }
                }
            }
        } catch (_: Exception) {
        }
    }
}
