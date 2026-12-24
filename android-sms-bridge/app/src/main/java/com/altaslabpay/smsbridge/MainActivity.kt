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
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions

class MainActivity : AppCompatActivity() {

    private lateinit var tvStatusBadge: TextView
    private lateinit var etServerUrl: EditText
    private lateinit var etDeviceKey: EditText
    private lateinit var etAllowedSenders: EditText
    private lateinit var cbForwardAllKeywords: CheckBox
    private lateinit var btnToggleBridge: Button
    private lateinit var tvQueueCount: TextView
    private lateinit var tvLogs: TextView

    private val qrScanLauncher = registerForActivityResult(ScanContract()) { result ->
        val raw = result.contents ?: return@registerForActivityResult
        applyScannedQrPayload(raw)
    }

    private val logReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            refreshLogsUi()
            etAllowedSenders.setText(BridgePrefs.getRawSendersInput(this@MainActivity))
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

        handleDeepLinkIntent(intent)
        ensureProminentConsentThenPermissions()
        refreshStatusUi()
        refreshLogsUi()

        findViewById<Button>(R.id.btnScanQrPair).setOnClickListener {
            val opts = ScanOptions().apply {
                setPrompt("Scan AltaslabPay Device Pairing QR from /dashboard/devices/")
                setBeepEnabled(false)
                setOrientationLocked(true)
            }
            qrScanLauncher.launch(opts)
        }

        findViewById<Button>(R.id.btnNotifAccess).setOnClickListener {
            try {
                startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS))
                Toast.makeText(this, "Enable AltaslabPay Instant Payment Listener for 0s screen-off capture!", Toast.LENGTH_LONG).show()
            } catch (_: Exception) {
                Toast.makeText(this, "Open Settings -> Notification Access manually.", Toast.LENGTH_LONG).show()
            }
        }

        findViewById<Button>(R.id.btnSyncRules).setOnClickListener {
            BridgePrefs.saveConfig(
                this,
                etServerUrl.text.toString(),
                etDeviceKey.text.toString(),
                etAllowedSenders.text.toString(),
                cbForwardAllKeywords.isChecked,
                BridgePrefs.isBridgeActive(this)
            )
            WebhookDispatcher.syncRemoteConfigAsync(this)
            Toast.makeText(this, "Syncing allowed payment senders from server...", Toast.LENGTH_SHORT).show()
        }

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
                if (!BridgePrefs.hasAcceptedConsent(this)) {
                    ensureProminentConsentThenPermissions()
                    return@setOnClickListener
                }
                if (!hasSmsPermission()) {
                    requestRequiredPermissions()
                    Toast.makeText(this, "Grant SMS permission first!", Toast.LENGTH_LONG).show()
                    return@setOnClickListener
                }
                if (etDeviceKey.text.toString().isBlank()) {
                    Toast.makeText(this, "Tap 'Scan QR to Pair' or enter your ALP-... Device Key!", Toast.LENGTH_LONG).show()
                    return@setOnClickListener
                }
                startBridgeNow()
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
            BridgePrefs.appendLog(this, "⚡ Sending test heartbeat ping to server...")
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

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleDeepLinkIntent(intent)
    }

    private fun handleDeepLinkIntent(intent: Intent?) {
        val dataStr = intent?.dataString ?: return
        applyScannedQrPayload(dataStr)
    }

    private fun applyScannedQrPayload(raw: String) {
        val parsed = BridgePrefs.parseQrPairingPayload(raw)
        if (parsed == null) {
            Toast.makeText(this, "Unrecognized QR format. Scan the QR from AltaslabPay Dashboard!", Toast.LENGTH_LONG).show()
            return
        }
        val (url, key) = parsed
        etServerUrl.setText(url)
        etDeviceKey.setText(key)
        BridgePrefs.appendLog(this, "📷 Paired via QR Code ($url)")
        WebhookDispatcher.syncRemoteConfigAsync(this)
        if (hasSmsPermission() && BridgePrefs.hasAcceptedConsent(this)) {
            startBridgeNow()
            WebhookDispatcher.postSmsAsync(
                this,
                "bKash",
                "You have received Tk 1.00 from 01700000000. TrxID PINGTEST01",
                queueOnFail = false
            )
        } else {
            BridgePrefs.saveConfig(
                this,
                url,
                key,
                etAllowedSenders.text.toString(),
                cbForwardAllKeywords.isChecked,
                false
            )
        }
        refreshStatusUi()
        Toast.makeText(this, "✓ Device Paired with $url!", Toast.LENGTH_LONG).show()
    }

    private fun startBridgeNow() {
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
        WebhookDispatcher.syncRemoteConfigAsync(this)
        BridgePrefs.appendLog(this, "🚀 24/7 Foreground SMS Bridge v${BridgePrefs.APP_VERSION} started!")
    }

    private fun ensureProminentConsentThenPermissions() {
        if (BridgePrefs.hasAcceptedConsent(this)) {
            requestRequiredPermissions()
            return
        }
        AlertDialog.Builder(this)
            .setTitle("Privacy & Payment SMS Disclosure")
            .setMessage(
                "AltaslabPay SMS Bridge reads incoming SMS & payment notifications ONLY to auto-verify MFS/Bank order receipts (bKash, Nagad, Rocket, Upay, CellFin, Banks) for your paired merchant store.\n\n" +
                "• Personal SMS messages and OTP / verification codes are blocked locally on your phone and NEVER leave your device.\n" +
                "• Data is transmitted securely over HTTPS to your configured AltaslabPay server."
            )
            .setCancelable(false)
            .setPositiveButton("I Agree & Continue") { _, _ ->
                BridgePrefs.setConsentAccepted(this, true)
                requestRequiredPermissions()
            }
            .setNegativeButton("Decline") { dlg, _ ->
                dlg.dismiss()
            }
            .show()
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

    private fun isNotifListenerEnabled(): Boolean {
        val flat = Settings.Secure.getString(contentResolver, "enabled_notification_listeners") ?: ""
        return flat.contains(packageName)
    }

    private fun refreshStatusUi() {
        val active = BridgePrefs.isBridgeActive(this)
        val nls = if (isNotifListenerEnabled()) " • 0s Screen-Off ON" else " • Enable 0s Listener"
        if (active) {
            tvStatusBadge.text = "● Bridge Active 24/7$nls"
            tvStatusBadge.setTextColor(0xFF10B981.toInt())
            btnToggleBridge.text = "Stop 24/7 SMS Bridge"
        } else {
            tvStatusBadge.text = "○ Bridge Stopped (v${BridgePrefs.APP_VERSION})"
            tvStatusBadge.setTextColor(0xFF94A3B8.toInt())
            btnToggleBridge.text = "Save & Start 24/7 SMS Bridge"
        }
    }

    private fun refreshLogsUi() {
        val qSize = BridgePrefs.getPendingQueue(this).size
        tvQueueCount.text = "Live Sync Console (Offline Queue: $qSize)"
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
