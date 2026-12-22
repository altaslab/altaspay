package com.altaslabpay.smsbridge

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build

class BootCompletedReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (!BridgePrefs.isBridgeActive(context)) return
        val svc = Intent(context, BridgeForegroundService::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            context.startForegroundService(svc)
        } else {
            context.startService(svc)
        }
        BridgePrefs.appendLog(context, "🔄 Phone rebooted — Bridge auto-resumed")
    }
}
