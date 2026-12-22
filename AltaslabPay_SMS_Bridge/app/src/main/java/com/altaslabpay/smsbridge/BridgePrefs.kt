package com.altaslabpay.smsbridge

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

object BridgePrefs {
    private const val PREF_NAME = "altaslabpay_bridge_v3"
    const val ACTION_LOG_UPDATED = "com.altaslabpay.smsbridge.LOG_UPDATED"

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREF_NAME, Context.MODE_PRIVATE)

    var isEnabled: Boolean = false

    fun getServerUrl(ctx: Context): String =
        prefs(ctx).getString("server_url", "https://8095-agrjglwefbne74246f53wj5rim.instabox.tech") ?: ""

    fun getDeviceKeys(ctx: Context): List<String> =
        (prefs(ctx).getString("device_keys", "") ?: "")
            .split(",", " ", "\n")
            .map { it.trim() }
            .filter { it.isNotEmpty() }

    fun getRawDeviceKeyInput(ctx: Context): String =
        prefs(ctx).getString("device_keys", "") ?: ""

    fun getAllowedSenders(ctx: Context): List<String> =
        (prefs(ctx).getString("allowed_senders", "bKash,NAGAD,16216,ROCKET,upay,CellFin,IBBL,DBBL,BANK,NPSB") ?: "")
            .split(",")
            .map { it.trim().uppercase(Locale.ROOT) }
            .filter { it.isNotEmpty() }

    fun getRawSendersInput(ctx: Context): String =
        prefs(ctx).getString("allowed_senders", "bKash,NAGAD,16216,ROCKET,upay,CellFin,IBBL,DBBL,BANK,NPSB") ?: ""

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
            .putString("server_url", serverUrl.trim().trimEnd('/'))
            .putString("device_keys", deviceKeys.trim())
            .putString("allowed_senders", allowedSenders.trim())
            .putBoolean("match_trx_kw", matchTrxKw)
            .putBoolean("bridge_active", active)
            .apply()
    }

    fun shouldForwardSms(ctx: Context, sender: String, body: String): Boolean {
        val upperBody = body.uppercase(Locale.ROOT)
        // Never forward OTP / verification codes
        if (upperBody.contains("OTP") || upperBody.contains("VERIFICATION CODE") || upperBody.contains("ONE TIME PASSWORD")) {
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
    fun enqueuePending(ctx: Context, sender: String, message: String) {
        val arr = JSONArray(prefs(ctx).getString("pending_queue", "[]") ?: "[]")
        val item = JSONObject().apply {
            put("sender", sender)
            put("message", message)
            put("ts", System.currentTimeMillis())
        }
        arr.put(item)
        // Cap offline queue at 200 items
        val trimmed = JSONArray()
        val start = maxOf(0, arr.length() - 200)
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
            .take(35)
        val updated = (listOf("[$stamp] $line") + existing).joinToString("\n")
        prefs(ctx).edit().putString("logs", updated).apply()
        ctx.sendBroadcast(android.content.Intent(ACTION_LOG_UPDATED).setPackage(ctx.packageName))
    }

    fun getLogs(ctx: Context): String =
        prefs(ctx).getString("logs", "Ready. Configure your Device Key and tap Start.") ?: ""

    fun clearLogs(ctx: Context) {
        prefs(ctx).edit().putString("logs", "Logs cleared.").apply()
        ctx.sendBroadcast(android.content.Intent(ACTION_LOG_UPDATED).setPackage(ctx.packageName))
    }
}