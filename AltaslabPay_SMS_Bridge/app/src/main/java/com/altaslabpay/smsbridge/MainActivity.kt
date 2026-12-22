package com.altaslabpay.smsbridge

import android.Manifest
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat

class MainActivity : AppCompatActivity() {

    private lateinit var tvStatusBadge: TextView
    private lateinit var etServerUrl: EditText
    private lateinit var etDeviceKey: EditText
    private lateinit var etAllowedSenders: EditText
    private lateinit var cbForwardAllKeywords: CheckBox
    private lateinit var btnToggleBridge: Button
    private lateinit var tvQueueCount: TextView
    private lateinit var tvLogs: TextView

    private val logReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            refreshLogsUi()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        tvStatusBadge = findViewById(R.id.tvStatusBadge)
        etServerUrl = findViewById(R.id.etServerUrl)
        etDeviceKey = findViewById(R.id.etDeviceKey)
        etAllowedSenders = findViewById(R.id.etAllowedSenders)
        cbForwardAllKeywords = findViewById(R.id.cbForwardAllKeywords)
        btnToggleBridge = findViewById(R.id.btnToggleBridge)
        tvQueueCount = findViewById(R.id.tvQueueCount)
        tvLogs = findViewById(R.id.tvLogs)

        etServerUrl.setText(BridgePrefs.getServerUrl(this))
        etDeviceKey.setText(BridgePrefs.getRawDeviceKeyInput(this))
        etAllowedSenders.setText(BridgePrefs.getRawSendersInput(this))
        cbForwardAllKeywords.isChecked = BridgePrefs.matchTrxKeyword(this)

        requestRequiredPermissions()
        refreshStatusUi()
        refreshLogsUi()

        btnToggleBridge.setOnClickListener {
            val currentlyActive = BridgePrefs.isBridgeActive(this)
            if (currentlyActive) {
                BridgePrefs.saveConfig(
                    this,
                    etServerUrl.text.toString(),
                    etDeviceKey.text.toString(),
                    etAllowedSenders.text.toString(),
                    cbForwardAllKeywords.isChecked,
                    false
                )
                stopService(Intent(this, BridgeForegroundService::class.java))
                BridgePrefs.appendLog(this, "⏹ Bridge stopped by user")
            } else {
                if (!hasSmsPermission()) {
                    requestRequiredPermissions()
                    Toast.makeText(this, "Grant SMS permission first!", Toast.LENGTH_LONG).show()
                    return@setOnClickListener
                }
                if (etDeviceKey.text.toString().isBlank()) {
                    Toast.makeText(this, "Enter your ALP-... Device Key!", Toast.LENGTH_LONG).show()
                    return@setOnClickListener
                }
                BridgePrefs.saveConfig(
                    this,
                    etServerUrl.text.toString(),
                    etDeviceKey.text.toString(),
                    etAllowedSenders.text.toString(),
                    cbForwardAllKeywords.isChecked,
                    true
                )
                val svc = Intent(this, BridgeForegroundService::class.java)
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    startForegroundService(svc)
                } else {
                    startService(svc)
                }
                BridgePrefs.appendLog(this, "🚀 24/7 Foreground SMS Bridge started!")
            }
            refreshStatusUi()
        }

        findViewById<Button>(R.id.btnBatteryOpt).setOnClickListener {
            requestIgnoreBatteryOptimizations()
        }

        findViewById<Button>(R.id.btnTestWebhook).setOnClickListener {
            BridgePrefs.saveConfig(
                this,
                etServerUrl.text.toString(),
                etDeviceKey.text.toString(),
                etAllowedSenders.text.toString(),
                cbForwardAllKeywords.isChecked,
                BridgePrefs.isBridgeActive(this)
            )
            BridgePrefs.appendLog(this, "⚡ Sending test heartbeat SMS to server...")
            WebhookDispatcher.postSmsAsync(
                this,
                "bKash",
                "You have received Tk 1.00 from 01700000000. Fee Tk 0.00. TrxID PINGTEST01",
                queueOnFail = false
            )
        }

        findViewById<Button>(R.id.btnClearLogs).setOnClickListener {
            BridgePrefs.clearLogs(this)
        }
    }

    override fun onResume() {
        super.onResume()
        val filter = IntentFilter(BridgePrefs.ACTION_LOG_UPDATED)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            registerReceiver(logReceiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            registerReceiver(logReceiver, filter)
        }
        refreshStatusUi()
        refreshLogsUi()
    }

    override fun onPause() {
        super.onPause()
        try { unregisterReceiver(logReceiver) } catch (_: Exception) {}
    }

    private fun refreshStatusUi() {
        val active = BridgePrefs.isBridgeActive(this)
        if (active) {
            tvStatusBadge.text = "● Bridge Active 24/7 (Listening)"
            tvStatusBadge.setTextColor(0xFF10B981.toInt())
            btnToggleBridge.text = "Stop 24/7 SMS Bridge"
        } else {
            tvStatusBadge.text = "○ Bridge Stopped"
            tvStatusBadge.setTextColor(0xFF94A3B8.toInt())
            btnToggleBridge.text = "Save & Start 24/7 SMS Bridge"
        }
    }

    private fun refreshLogsUi() {
        val qSize = BridgePrefs.getPendingQueue(this).size
        tvQueueCount.text = "Live Webhook Delivery Log (Retry Queue: $qSize)"
        tvLogs.text = BridgePrefs.getLogs(this)
    }

    private fun hasSmsPermission(): Boolean {
        return ContextCompat.checkSelfPermission(this, Manifest.permission.RECEIVE_SMS) ==
            PackageManager.PERMISSION_GRANTED
    }

    private fun requestRequiredPermissions() {
        val perms = mutableListOf(
            Manifest.permission.RECEIVE_SMS,
            Manifest.permission.READ_SMS
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            perms.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        val missing = perms.filter {
            ContextCompat.checkSelfPermission(this, it) != PackageManager.PERMISSION_GRANTED
        }
        if (missing.isNotEmpty()) {
            ActivityCompat.requestPermissions(this, missing.toTypedArray(), 101)
        }
    }

    private fun requestIgnoreBatteryOptimizations() {
        try {
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            if (!pm.isIgnoringBatteryOptimizations(packageName)) {
                val intent = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).apply {
                    data = Uri.parse("package:$packageName")
                }
                startActivity(intent)
            } else {
                Toast.makeText(this, "Battery Saver already unrestricted!", Toast.LENGTH_SHORT).show()
            }
        } catch (_: Exception) {
            startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
        }
    }
}
