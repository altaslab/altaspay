package com.altaslabpay.smsbridge

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import org.json.JSONObject
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.Executors

object WebhookDispatcher {
    private val executor = Executors.newSingleThreadExecutor()

    private fun getBatteryPct(ctx: Context): Int {
        return try {
            val iFilter = IntentFilter(Intent.ACTION_BATTERY_CHANGED)
            val status = ctx.registerReceiver(null, iFilter)
            val level = status?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
            val scale = status?.getIntExtra(BatteryManager.EXTRA_SCALE, -1) ?: -1
            if (level >= 0 && scale > 0) (level * 100 / scale) else 100
        } catch (_: Exception) {
            100
        }
    }

    fun syncRemoteConfigAsync(ctx: Context) {
        val appCtx = ctx.applicationContext
        executor.execute {
            val baseUrl = BridgePrefs.getServerUrl(appCtx).trimEnd('/')
            if (baseUrl.isBlank()) return@execute
            var conn: HttpURLConnection? = null
            try {
                conn = (URL("$baseUrl/api/v1/sms/config").openConnection() as HttpURLConnection).apply {
                    requestMethod = "GET"
                    connectTimeout = 8000
                    readTimeout = 8000
                }
                if (conn.responseCode in 200..299) {
                    val text = conn.inputStream.bufferedReader().use { it.readText() }
                    val obj = JSONObject(text)
                    val senders = obj.optString("allowed_senders", "")
                    if (senders.isNotBlank()) {
                        BridgePrefs.updateAllowedSendersOnly(appCtx, senders)
                    }
                    val latestVer = obj.optString("apk_version_name", BridgePrefs.APP_VERSION)
                    if (latestVer != BridgePrefs.APP_VERSION) {
                        BridgePrefs.appendLog(appCtx, "ℹ️ New APK v$latestVer available on dashboard!")
                    } else {
                        BridgePrefs.appendLog(appCtx, "🔄 Synced dynamic sender rules from server")
                    }
                }
            } catch (_: Exception) {
            } finally {
                conn?.disconnect()
            }
        }
    }

    fun postSmsAsync(ctx: Context, sender: String, message: String, queueOnFail: Boolean = true) {
        val appCtx = ctx.applicationContext
        executor.execute {
            val ok = sendNow(appCtx, sender, message)
            if (!ok && queueOnFail) {
                BridgePrefs.enqueuePending(appCtx, sender, message)
                BridgePrefs.appendLog(appCtx, "⚠️ Offline — queued SMS from $sender for auto-sync")
            } else if (ok) {
                flushQueueSync(appCtx)
            }
        }
    }

    fun flushQueueAsync(ctx: Context) {
        val appCtx = ctx.applicationContext
        executor.execute { flushQueueSync(appCtx) }
    }

    private fun flushQueueSync(ctx: Context) {
        val pending = BridgePrefs.getPendingQueue(ctx)
        if (pending.isEmpty()) return
        val stillFailing = mutableListOf<JSONObject>()
        for (item in pending) {
            val s = item.optString("sender", "MFS")
            val m = item.optString("message", "")
            if (!sendNow(ctx, s, m)) {
                stillFailing.add(item)
            }
        }
        BridgePrefs.savePendingQueue(ctx, stillFailing)
    }

    private fun sendNow(ctx: Context, sender: String, message: String): Boolean {
        val baseUrl = BridgePrefs.getServerUrl(ctx)
        val keys = BridgePrefs.getDeviceKeys(ctx)
        if (baseUrl.isBlank() || keys.isEmpty()) {
            BridgePrefs.appendLog(ctx, "❌ Missing Server URL or Device Key")
            return false
        }

        val endpoint = "${baseUrl.trimEnd('/')}/api/v1/sms/incoming"
        val battery = getBatteryPct(ctx)
        var allSucceeded = true

        for (dKey in keys) {
            var conn: HttpURLConnection? = null
            try {
                conn = (URL(endpoint).openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"
                    connectTimeout = 10000
                    readTimeout = 10000
                    doOutput = true
                    setRequestProperty("Content-Type", "application/json; charset=UTF-8")
                    setRequestProperty("X-Device-Key", dKey)
                    setRequestProperty("X-App-Version", BridgePrefs.APP_VERSION)
                }

                val payload = JSONObject().apply {
                    put("device_key", dKey)
                    put("sender", sender)
                    put("message", message)
                    put("battery", battery)
                    put("app_version", BridgePrefs.APP_VERSION)
                }

                OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { writer ->
                    writer.write(payload.toString())
                    writer.flush()
                }

                val code = conn.responseCode
                val respText = (if (code in 200..299) conn.inputStream else conn.errorStream)
                    ?.bufferedReader()?.use { it.readText() } ?: ""

                if (code in 200..299) {
                    val obj = try { JSONObject(respText) } catch (_: Exception) { JSONObject() }
                    val matched = obj.optString("matched_invoice", "")
                    val balSt = obj.optString("balance_status", "")
                    val suffix = buildString {
                        if (balSt.isNotEmpty()) append(" [$balSt]")
                        if (matched.isNotEmpty()) append(" → Matched $matched!")
                    }
                    BridgePrefs.appendLog(ctx, "✅ [$sender] HTTP $code$suffix")
                } else {
                    allSucceeded = false
                    BridgePrefs.appendLog(ctx, "⚠️ [$sender] HTTP $code: ${respText.take(70)}")
                }
            } catch (e: Exception) {
                allSucceeded = false
                BridgePrefs.appendLog(ctx, "❌ Network error: ${e.localizedMessage ?: "Connection failed"}")
            } finally {
                conn?.disconnect()
            }
        }
        return allSucceeded
    }
}
