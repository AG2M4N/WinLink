package expo.modules.winlinkmoonlight

import android.app.Activity
import android.app.Application
import android.content.Context
import android.content.Intent
import android.hardware.display.DisplayManager
import android.opengl.EGL14
import android.opengl.EGLConfig
import android.opengl.GLES20
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.preference.PreferenceManager
import android.util.Base64
import android.util.Log
import android.view.Display
import com.limelight.Game
import com.limelight.binding.crypto.AndroidCryptoProvider
import com.limelight.nvstream.http.ComputerDetails
import com.limelight.nvstream.http.NvHTTP
import com.limelight.nvstream.http.PairingManager
import com.limelight.preferences.GlPreferences
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.exception.Exceptions
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.io.ByteArrayInputStream
import java.io.InterruptedIOException
import java.lang.ref.WeakReference
import java.net.SocketException
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate

/**
 * The only file on the phone that knows Moonlight (the computers' are src/stream_view.py and src/stream_pair.py). It uses what
 * Moonlight's own pages use: NvHTTP and PairingManager to get to know a computer, its settings, and its screen `Game`, which
 * shows the picture. Who may open what is decided by WinLink, over its own link (src/core/screen.ts).
 */
class WinlinkMoonlightModule : Module() {
  private val context: Context get() = appContext.reactContext ?: throw Exceptions.ReactContextLost()
  private var game: WeakReference<Activity>? = null
  private var since = 0L

  private val watch = object : Application.ActivityLifecycleCallbacks {
    override fun onActivityCreated(a: Activity, b: Bundle?) {
      if (a is Game) { game = WeakReference(a); since = SystemClock.elapsedRealtime() }
    }
    override fun onActivityDestroyed(a: Activity) {
      if (a is Game && a.isFinishing) {
        game = null
        try { sendEvent("onClosed", mapOf("seconds" to (SystemClock.elapsedRealtime() - since) / 1000)) } catch (e: Throwable) {}
      }
    }
    override fun onActivityStarted(a: Activity) {}
    override fun onActivityResumed(a: Activity) {}
    override fun onActivityPaused(a: Activity) {}
    override fun onActivityStopped(a: Activity) {}
    override fun onActivitySaveInstanceState(a: Activity, b: Bundle) {}
  }

  override fun definition() = ModuleDefinition {
    Name("WinlinkMoonlight")
    Events("onClosed")

    OnCreate { (context.applicationContext as Application).registerActivityLifecycleCallbacks(watch) }
    OnDestroy { (appContext.reactContext?.applicationContext as? Application)?.unregisterActivityLifecycleCallbacks(watch) }

    Function("available") { true }

    Function("display") {
      val d = (context.getSystemService(Context.DISPLAY_SERVICE) as DisplayManager).getDisplay(Display.DEFAULT_DISPLAY)
      val m = d.mode
      val best = d.supportedModes.filter { it.physicalWidth == m.physicalWidth && it.physicalHeight == m.physicalHeight }.maxOf { it.refreshRate }
      mapOf("w" to maxOf(m.physicalWidth, m.physicalHeight), "h" to minOf(m.physicalWidth, m.physicalHeight), "hz" to Math.round(best),
        "scale" to context.resources.configuration.densityDpi * 100 / 160)
    }

    AsyncFunction("look") { host: String, port: Int, cert: String? -> said {
      val http = http(host, port, cert)
      val info = http.getServerInfo(true)
      mapOf("id" to http.getComputerDetails(info).uuid, "paired" to (cert != null && http.getPairState(info) == PairingManager.PairState.PAIRED))
    } }

    AsyncFunction("pair") { host: String, port: Int, digits: String -> said {
      val http = http(host, port, null)
      val pairing = http.pairingManager
      val state = pairing.pair(http.getServerInfo(true), digits)
      if (state != PairingManager.PairState.PAIRED) throw CodedException("NOT_PAIRED", "they didn't get to know each other ($state)", null)
      Base64.encodeToString(pairing.pairedCert.encoded, Base64.NO_WRAP)
    } }

    AsyncFunction("open") { where: Map<String, Any>, how: Map<String, Any> -> said {
      val activity = appContext.currentActivity ?: throw Exceptions.MissingActivity()
      val host = where["host"] as String
      val port = (where["port"] as Number).toInt()
      val cert = where["cert"] as String
      val http = http(host, port, cert)
      val info = http.getServerInfo(true)
      val app = http.getAppByName(where["app"] as String) ?: http.getAppByName("Desktop") ?: throw CodedException("NO_APP", "there's nothing to open", null)
      settings(how)
      chip()
      activity.startActivity(Intent(activity, Game::class.java)
        .putExtra(Game.EXTRA_HOST, host).putExtra(Game.EXTRA_PORT, port).putExtra(Game.EXTRA_HTTPS_PORT, http.getHttpsPort(info))
        .putExtra(Game.EXTRA_APP_NAME, app.appName).putExtra(Game.EXTRA_APP_ID, app.appId).putExtra(Game.EXTRA_APP_HDR, false)
        .putExtra(Game.EXTRA_UNIQUEID, "0123456789ABCDEF")              // (all Moonlights have this one)
        .putExtra(Game.EXTRA_PC_UUID, where["id"] as String).putExtra(Game.EXTRA_PC_NAME, where["name"] as String)
        .putExtra(Game.EXTRA_SERVER_CERT, x509(cert).encoded))
    } }

    Function("close") { game?.get()?.let { a -> a.runOnUiThread { a.finish() } } }
  }

  /** Tells the other side of the bridge whether that computer just didn't answer, or something went wrong in here, and what. */
  private fun <T> said(f: () -> T): T = try { f() } catch (e: CodedException) { throw e } catch (e: Throwable) {
    val silent = e is SocketException || e is InterruptedIOException          // (refused, no way there, broken off; no answer in time)
    throw CodedException(if (silent) "NO_ANSWER" else "MOONLIGHT",
      generateSequence(e) { it.cause }.take(4).joinToString(", because of ") { "${it.javaClass.simpleName}: ${it.message}" }, e)
  }

  private fun http(host: String, port: Int, cert: String?) =
    NvHTTP(ComputerDetails.AddressTuple(host, port), 0, null, cert?.let { x509(it) }, AndroidCryptoProvider(context))

  private fun x509(cert: String) =
    CertificateFactory.getInstance("X.509").generateCertificate(ByteArrayInputStream(Base64.decode(cert, Base64.DEFAULT))) as X509Certificate

  /** The name of the phone's graphics chip, which Moonlight chooses the video format and the decoder's settings by. Its start page looks it up
   *  (PcView.java there), and nobody sees that page here. Without it, phones with Qualcomm's chips get the older format. */
  private fun chip() {
    val its = GlPreferences.readPreferences(context)
    if (its.glRenderer.isNotEmpty() && its.savedFingerprint == Build.FINGERPRINT) return
    try {
      val d = EGL14.eglGetDisplay(EGL14.EGL_DEFAULT_DISPLAY)
      EGL14.eglInitialize(d, IntArray(1), 0, IntArray(1), 0)
      val found = arrayOfNulls<EGLConfig>(1)
      EGL14.eglChooseConfig(d, intArrayOf(EGL14.EGL_RENDERABLE_TYPE, EGL14.EGL_OPENGL_ES2_BIT, EGL14.EGL_SURFACE_TYPE, EGL14.EGL_PBUFFER_BIT, EGL14.EGL_NONE),
        0, found, 0, 1, IntArray(1), 0)
      val c = EGL14.eglCreateContext(d, found[0], EGL14.EGL_NO_CONTEXT, intArrayOf(EGL14.EGL_CONTEXT_CLIENT_VERSION, 2, EGL14.EGL_NONE), 0)
      val s = EGL14.eglCreatePbufferSurface(d, found[0], intArrayOf(EGL14.EGL_WIDTH, 1, EGL14.EGL_HEIGHT, 1, EGL14.EGL_NONE), 0)
      EGL14.eglMakeCurrent(d, s, s, c)
      GLES20.glGetString(GLES20.GL_RENDERER)?.let { its.glRenderer = it; its.savedFingerprint = Build.FINGERPRINT; its.writePreferences() }
      EGL14.eglMakeCurrent(d, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_SURFACE, EGL14.EGL_NO_CONTEXT)
      EGL14.eglDestroySurface(d, s); EGL14.eglDestroyContext(d, c); EGL14.eglReleaseThread()          // (not the display: the app draws with it)
    } catch (e: RuntimeException) {
      Log.w("WinLink", "the graphics chip's name: $e")
    }
  }

  /** What its settings page would write (PreferenceConfiguration.java there). */
  private fun settings(how: Map<String, Any>) {
    fun number(name: String) = (how[name] as Number).toInt()
    @Suppress("DEPRECATION")
    PreferenceManager.getDefaultSharedPreferences(context).edit()
      .putString("list_resolution", "${number("w")}x${number("h")}").putString("list_fps", "${number("hz")}")
      .putInt("seekbar_bitrate_kbps", number("kbit")).putBoolean("checkbox_unlock_fps", true)
      .putString("video_format", "auto").putBoolean("checkbox_enable_sops", false).putBoolean("checkbox_host_audio", false)
      .putBoolean("checkbox_disable_warnings", true)                    // WinLink chooses the picture, and says so itself
      .putBoolean("checkbox_touchscreen_trackpad", how["direct"] != true)
      .putBoolean("checkbox_show_onscreen_controls", how["buttons"] == true)
      .commit()
  }
}
