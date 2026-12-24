package com.altaslabpay.smsbridge

import android.content.Context
import android.net.Uri
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

object BridgePrefs {
    private const val PREF_NAME = "altaslabpay_bridge_v4"
    const val APP_VERSION = "4.0.0"
    const val DEFAULT_SERVER_URL = "https://pay.altaslab.com"
    const val DEFAULT_SENDERS = "bKash,16247,NAGAD,16167,16216,ROCKET,UPAY,16268,CELLFIN,16259,IBBL,DBBL,BRAC,CITY,BANK,NPSB"
    const val ACTION_LOG_UPDATED = "com.altaslabpay.smsbridge.LOG_UPDATED"

    private val recentFingerprints = LinkedHashSet<String>()

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)

    fun hasAcceptedConsent(ctx: Context): Boolean =
        prefs(ctx).getBoolean("consent_accepted", false)

    fun setConsentAccepted(ctx: Context, accepted: Boolean) {
        prefs(ctx).edit().putBoolean("consent_accepted", accepted).apply()
    }

    fun getServerUrl(ctx: Context): String =
        (prefs(ctx).getString("server_url", DEFAULT_SERVER_URL) ?: DEFAULT_SERVER_URL).ifBlank { DEFAULT_SERVER_URL }

    fun getDeviceKeys(ctx: Context): List<String> =
        (prefs(ctx).getString("device_keys", "") ?: "")
            .split(",", " ", "\n")
            .map { it.trim() }
            .filter { it.isNotEmpty() }

    fun getRawDeviceKeyInput(ctx: Context): String =
        prefs(ctx).getString("device_keys", "") ?: ""

    fun getAllowedSenders(ctx: Context): List<String> =
        (prefs(ctx).getString("allowed_senders", DEFAULT_SENDERS) ?: DEFAULT_SENDERS)
            .split(",")
            .map { it.trim().uppercase(Locale.ROOT) }
            .filter { it.isNotEmpty() }

    fun getRawSendersInput(ctx: Context): String =
        prefs(ctx).getString("allowed_senders", DEFAULT_SENDERS) ?: DEFAULT_SENDERS

    fun updateAllowedSendersOnly(ctx: Context, sendersCsv: String) {
        if (sendersCsv.isNotBlank()) {
            prefs(ctx).edit().putString("allowed_senders", sendersCsv.trim()).apply()
        }
    }

    fun matchTrxKeyword(ctx: Context): Boolean =
        prefs(ctx).getBoolean("match_trx_kw", true)

    fun isBridgeActive(ctx: Context): Boolean =
        prefs(ctx).getBoolean("bridge_active", false)

    fun saveConfig(
        ctx: Context,
        serverUrl: String,
        deviceKeys: String,
        allowedSenders: String,
        matchTrxKw: Boolean,
        active: Boolean
    ) {
        prefs(ctx).edit()
            .putString("server_url", serverUrl.trim().trimEnd('/').ifBlank { DEFAULT_SERVER_URL })
            .putString("device_keys", deviceKeys.trim())
            .putString("allowed_senders", allowedSenders.trim().ifBlank { DEFAULT_SENDERS })
            .putBoolean("match_trx_kw", matchTrxKw)
            .putBoolean("bridge_active", active)
            .apply()
    }

    fun parseQrPairingPayload(raw: String): Pair<String, String>? {
        val text = raw.trim()
        if (text.startsWith("altaspay://pair", ignoreCase = true)) {
            val uri = Uri.parse(text)
            val url = (uri.getQueryParameter("url") ?: DEFAULT_SERVER_URL).trim().trimEnd('/')
            val key = (uri.getQueryParameter("key") ?: "").trim()
            if (key.isNotEmpty()) return Pair(url, key)
        }
        if (text.startsWith("{")) {
            return try {
                val obj = JSONObject(text)
                val url = obj.optString("url", DEFAULT_SERVER_URL).trim().trimEnd('/')
                val key = obj.optString("key", "").trim()
                if (key.isNotEmpty()) Pair(url, key) else null
            } catch (_: Exception) {
                null
            }
        }
        if (text.startsWith("ALP-", ignoreCase = true)) {
            return Pair(DEFAULT_SERVER_URL, text)
        }
        return null
    }

    fun shouldForwardSms(ctx: Context, sender: String, body: String): Boolean {
        val upperBody = body.uppercase(Locale.ROOT)
        // Strict on-device OTP & personal code shield
        if (
            upperBody.contains("OTP") ||
            upperBody.contains("VERIFICATION CODE") ||
            upperBody.contains("ONE TIME PASSWORD") ||
            upperBody.contains("SECRET CODE") ||
            upperBody.contains("NEVER SHARE")
        ) {
            if (!upperBody.contains("TRXID") && !upperBody.contains("TXNID")) {
                return false
            }
        }
        val upperSender = sender.uppercase(Locale.ROOT)
        val allowed = getAllowedSenders(ctx)
        if (allowed.any { upperSender.contains(it) }) return true

        if (matchTrxKeyword(ctx)) {
            val hasTrx = upperBody.contains("TRXID") || upperBody.contains("TXNID") || upperBody.contains("NPSB")
            val hasMoney = upperBody.contains("TK") || upperBody.contains("BDT") || upperBody.contains("RECEIVED")
            if (hasTrx && hasMoney) return true
        }
        return false
    }

    @Synchronized
    fun claimUniquePaymentFingerprint(body: String): Boolean {
        val rx = Regex("""(?:TRXID|TXNID|TRX\s*ID|TXN\s*ID|REF(?:ERENCE)?)\s*[:.#-]?\s*([A-Z0-9]{6,28})""", RegexOption.IGNORE_CASE)
        val trx = rx.find(body)?.groupValues?.getOrNull(1)?.uppercase(Locale.ROOT)
        val fp = if (!trx.isNullOrBlank()) "trx_$trx" else "hash_${body.trim().hashCode()}"
        if (recentFingerprints.contains(fp)) return false
        recentFingerprints.add(fp)
        if (recentFingerprints.size > 300) {
            val first = recentFingerprints.first()
            recentFingerprints.remove(first)
        }
        return true
    }

    @Synchronized
    fun enqueuePending(ctx: Context, sender: String, message: String) {
        val arr = JSONArray(prefs(ctx).getString("pending_queue", "[]") ?: "[]")
        val item = JSONObject().apply {
            put("sender", sender)
            put("message", message)
            put("ts", System.currentTimeMillis())
        }
        arr.put(item)
        val trimmed = JSONArray()
        val start = maxOf(0, arr.length() - 250)
        for (i in start until arr.length()) {
            trimmed.put(arr.getJSONObject(i))
        }
        prefs(ctx).edit().putString("pending_queue", trimmed.toString()).apply()
    }

    @Synchronized
    fun getPendingQueue(ctx: Context): List<JSONObject> {
        val arr = JSONArray(prefs(ctx).getString("pending_queue", "[]") ?: "[]")
        val out = mutableListOf<JSONObject>()
        for (i in 0 until arr.length()) out.add(arr.getJSONObject(i))
        return out
    }

    @Synchronized
    fun savePendingQueue(ctx: Context, remaining: List<JSONObject>) {
        val arr = JSONArray()
        remaining.forEach { arr.put(it) }
        prefs(ctx).edit().putString("pending_queue", arr.toString()).apply()
    }

    @Synchronized
    fun appendLog(ctx: Context, line: String) {
        val stamp = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
        val existing = (prefs(ctx).getString("logs", "") ?: "")
            .lines()
            .filter { it.isNotBlank() }
            .take(40)
        val updated = (listOf("[$stamp] $line") + existing).joinToString("\n")
        prefs(ctx).edit().putString("logs", updated).apply()
        ctx.sendBroadcast(android.content.Intent(ACTION_LOG_UPDATED).setPackage(ctx.packageName))
    }

    fun getLogs(ctx: Context): String =
        prefs(ctx).getString("logs", "Ready. Tap 'Scan QR to Pair' or enter your ALP-... key and tap Start.") ?: ""

    fun clearLogs(ctx: Context) {
        prefs(ctx).edit().putString("logs", "Logs cleared.").apply()
        ctx.sendBroadcast(android.content.Intent(ACTION_LOG_UPDATED).setPackage(ctx.packageName))
    }
}