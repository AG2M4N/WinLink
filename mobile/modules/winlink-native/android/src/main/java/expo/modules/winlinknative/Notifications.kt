package expo.modules.winlinknative

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context

/** WinLink's notifications: each kind has its own channel (quiet), made the first time it's used. */
object Notifications {
  fun manager(ctx: Context) = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

  /** A builder on the channel id, creating it (named for Android's settings) if it's missing. */
  fun builder(ctx: Context, channel: String, name: String): Notification.Builder {
    val nm = manager(ctx)
    if (nm.getNotificationChannel(channel) == null) {
      nm.createNotificationChannel(NotificationChannel(channel, name, NotificationManager.IMPORTANCE_LOW))
    }
    return Notification.Builder(ctx, channel)
  }
}
