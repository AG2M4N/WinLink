package expo.modules.winlinknative

import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.Log
import android.util.TypedValue
import android.view.Gravity
import android.view.WindowManager
import android.widget.TextView

/** "Tap to send" mode of ClipWatcher: after a copy, a small "Send to PC" button appears near the
 * bottom of the screen for a few seconds, over whatever app is open. Tapping it reads the clipboard
 * (through ClipOverlay, which takes the focus Android asks for) and sends it; ignoring it sends nothing.
 *
 * The button itself never takes the focus or the keyboard, and touches anywhere else go to the app
 * below as usual. Needs "display over other apps", like ClipOverlay. */
object ClipBubble {
  private const val SHOW_MS = 5000L
  private const val SENT_MS = 900L
  private val main = Handler(Looper.getMainLooper())
  private var view: TextView? = null
  private val hide = Runnable { remove() }

  /** Set by the JS side: a computer is connected and clipboard sharing is on. While false (or with
   * WinLink's JS not running), there's nowhere to send a copy, so the button isn't shown. */
  @Volatile var hasTargets = false

  /** Shows the button (or restarts its timer if it's already up); false if it can't be drawn.
   * True without showing anything when there's nowhere to send (the copy is simply not offered). */
  fun show(ctx: Context): Boolean {
    if (!Settings.canDrawOverlays(ctx)) return false
    if (!hasTargets || Bridge.module == null) return true
    val app = ctx.applicationContext
    main.post { add(app) }
    return true
  }

  private fun dp(ctx: Context, v: Float) =
    TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, ctx.resources.displayMetrics).toInt()

  private fun add(ctx: Context) {
    main.removeCallbacks(hide)
    view?.let { v ->                                // already showing: a new copy, keep it up longer
      v.text = "💻  Send to PC"
      v.isEnabled = true
      main.postDelayed(hide, SHOW_MS)
      return
    }
    val wm = ctx.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    val v = TextView(ctx).apply {
      text = "💻  Send to PC"
      setTextColor(Color.parseColor("#0E0E0E"))
      setTypeface(typeface, Typeface.BOLD)
      setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
      setPadding(dp(ctx, 18f), dp(ctx, 11f), dp(ctx, 18f), dp(ctx, 11f))
      background = GradientDrawable().apply {
        setColor(Color.parseColor("#F7EB67"))        // the app's yellow (App.tsx)
      }
      elevation = dp(ctx, 6f).toFloat()
      contentDescription = "Send what you copied to your computers"
      setOnClickListener { tapped(ctx) }
    }
    val lp = WindowManager.LayoutParams(
      WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.WRAP_CONTENT,
      WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
      // Never takes the focus or the keyboard; touches outside it go to the app below.
      WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
      PixelFormat.TRANSLUCENT)
    // Bottom right, above the navigation bar (Android's own copy preview sits bottom left).
    lp.gravity = Gravity.BOTTOM or Gravity.END
    lp.x = dp(ctx, 16f)
    lp.y = dp(ctx, 96f)
    lp.title = "WinLink send to PC"
    try {
      wm.addView(v, lp)
    } catch (e: Throwable) {
      Log.w("WinLink", "send bubble: couldn't add the window: ${e.message}")
      return
    }
    view = v
    main.postDelayed(hide, SHOW_MS)
  }

  private fun tapped(ctx: Context) {
    val v = view ?: return
    v.isEnabled = false
    main.removeCallbacks(hide)
    // Read through the 1-pixel window, which may take the focus (this button can't).
    val started = ClipOverlay.read(ctx) { body, _ ->
      val sent = body != null && Bridge.send("onClipboardShare", body)
      view?.text = when {
        body == null -> "Couldn't read the copy"
        sent -> "✓  Sending"
        else -> "Open WinLink first"
      }
      main.postDelayed(hide, SENT_MS)
    }
    if (!started) remove()
  }

  private fun remove() {
    main.removeCallbacks(hide)
    val v = view ?: return
    view = null
    try { (v.context.getSystemService(Context.WINDOW_SERVICE) as WindowManager).removeView(v) } catch (e: Throwable) {}
  }
}
