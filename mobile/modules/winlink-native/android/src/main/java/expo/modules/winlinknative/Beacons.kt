package expo.modules.winlinknative

import android.os.SystemClock
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.SocketTimeoutException
import kotlin.concurrent.thread

private const val PORT = 50556
private const val EVERY_MS = 3000L

/**
 * What WinLink on a computer tells its whole network every 1.5 seconds: "I'm here" (src/net.py, _beacon). Bonjour asks three times, then
 * waits for half a minute, and over Wi‑Fi its answers often get lost; of these, one soon comes through. The phone says the same while
 * WinLink is on its screen, so computers find it as quickly.
 */
class Beacons(private val heard: (text: String, from: String) -> Unit) {
  @Volatile private var socket: DatagramSocket? = null

  @Synchronized fun start(mine: String) {
    stop()
    val s = try {
      DatagramSocket(null).apply { reuseAddress = true; broadcast = true; soTimeout = 1000; bind(InetSocketAddress(PORT)) }
    } catch (e: IOException) { return }
    socket = s
    thread(isDaemon = true, name = "winlink-beacons") {
      val said = mine.toByteArray()
      val told = HashMap<String, Long>()               // address -> when it was last passed on
      val buf = ByteArray(2048)
      var next = 0L
      while (!s.isClosed) {
        if (SystemClock.elapsedRealtime() >= next) {
          next = SystemClock.elapsedRealtime() + EVERY_MS
          for (to in everyone()) try { s.send(DatagramPacket(said, said.size, to, PORT)) } catch (e: IOException) {}
        }
        try {
          val p = DatagramPacket(buf, buf.size)
          s.receive(p)
          val from = p.address.hostAddress ?: continue
          val now = SystemClock.elapsedRealtime()
          if (now - (told[from] ?: -EVERY_MS) < EVERY_MS || told.size > 200) continue
          told[from] = now
          heard(String(p.data, p.offset, p.length, Charsets.UTF_8), from)
        } catch (e: SocketTimeoutException) {
        } catch (e: IOException) { if (!s.isClosed) SystemClock.sleep(500) }
      }
    }
  }

  @Synchronized fun stop() {
    socket?.close()
    socket = null
  }

  /** "To all" on every Wi‑Fi or cable network the phone is on. (Mobile data has no such address.) */
  private fun everyone(): List<InetAddress> = try {
    NetworkInterface.getNetworkInterfaces()?.toList().orEmpty().filter { it.isUp && !it.isLoopback }
      .flatMap { it.interfaceAddresses }.mapNotNull { it.broadcast }
  } catch (e: IOException) { emptyList() }
}
