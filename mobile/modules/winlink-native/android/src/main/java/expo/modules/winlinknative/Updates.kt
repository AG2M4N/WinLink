package expo.modules.winlinknative

import android.content.Context
import android.content.Intent
import androidx.core.content.FileProvider
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/** New versions of WinLink for this phone (the JS side finds them on GitHub, see src/updates.ts):
 * downloads the APK, checks it against the SHA-256 the release publishes, and opens Android's
 * installer with it. Android always asks the person to confirm; the update keeps WinLink's data
 * because the release APKs are signed with the same key. */
object Updates {
  private fun dir(ctx: Context) = File(ctx.cacheDir, "winlink-update")

  /** "Full" (with the computer's mouse and keyboard on this phone) or "Basic": which APK to fetch. */
  fun flavor(ctx: Context) = if (RemoteInputService.available(ctx)) "Full" else "Basic"

  /** Downloads url to a file named name and returns its path; throws if its SHA-256 isn't sha256. */
  fun download(ctx: Context, url: String, name: String, sha256: String, progress: (Double) -> Unit): String {
    val d = dir(ctx)
    d.deleteRecursively()                       // earlier downloads aren't needed any more
    d.mkdirs()
    val out = File(d, File(name).name)
    val part = File(d, out.name + ".part")
    val conn = URL(url).openConnection() as HttpURLConnection
    conn.instanceFollowRedirects = true         // GitHub sends release files from another https host
    conn.connectTimeout = 20000
    conn.readTimeout = 60000
    conn.setRequestProperty("User-Agent", "WinLink-updater")
    try {
      if (conn.responseCode != 200) throw IllegalStateException("the download failed (HTTP ${conn.responseCode})")
      val size = conn.contentLengthLong
      val md = MessageDigest.getInstance("SHA-256")
      var done = 0L
      var last = 0L
      conn.inputStream.use { input ->
        part.outputStream().use { output ->
          val buf = ByteArray(1 shl 16)
          while (true) {
            val n = input.read(buf)
            if (n < 0) break
            output.write(buf, 0, n)
            md.update(buf, 0, n)
            done += n
            val now = System.currentTimeMillis()
            if (size > 0 && now - last > 300) {
              last = now
              progress(done.toDouble() / size)
            }
          }
        }
      }
      val got = md.digest().joinToString("") { "%02x".format(it) }
      if (!got.equals(sha256, ignoreCase = true)) {
        part.delete()
        throw IllegalStateException("the download doesn't match the release (its SHA-256 differs); nothing was installed")
      }
      if (!part.renameTo(out)) throw IllegalStateException("couldn't save the download")
      progress(1.0)
      return out.absolutePath
    } finally {
      conn.disconnect()
    }
  }

  /** Opens Android's installer with the downloaded APK. */
  fun install(ctx: Context, path: String) {
    val file = File(path)
    if (file.parentFile?.canonicalPath != dir(ctx).canonicalPath) throw IllegalArgumentException("not a WinLink download")
    val uri = FileProvider.getUriForFile(ctx, ctx.packageName + ".winlinkclip", file)
    ctx.startActivity(Intent(Intent.ACTION_VIEW)
      .setDataAndType(uri, "application/vnd.android.package-archive")
      .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK))
  }
}
