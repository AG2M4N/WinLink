package expo.modules.winlinknative

import android.os.Handler
import android.os.Looper
import android.print.PrintAttributes
import android.print.PrinterCapabilitiesInfo
import android.print.PrinterId
import android.print.PrinterInfo
import android.printservice.PrintJob
import android.printservice.PrintService
import android.printservice.PrinterDiscoverySession
import android.util.Log
import java.io.File

/** WinLink as a print service: the printers your computers share show up in every app's Print
 * screen (after turning WinLink on in Settings › Connected devices › Printing). Android hands over
 * the finished PDF; the JS side sends it to the computer (src/core/node.ts print), which prints it. */
class PrintToComputer : PrintService() {
  companion object {
    private val main = Handler(Looper.getMainLooper())
    /** Printers on connected computers: id ("computer id\nprinter name") -> shown name. Set by JS.
     * (Not called "printers": inside a discovery session that name is Android's own list.) */
    @Volatile var shared: List<Pair<String, String>> = emptyList()
      private set
    private val sessions = mutableSetOf<Session>()
    private val jobs = mutableMapOf<String, PrintJob>()

    fun setPrinters(list: List<Pair<String, String>>) {
      shared = list
      main.post { sessions.toList().forEach { it.push() } }
    }

    /** The JS side finished sending a job: tell Android how it went. */
    fun finished(id: String, ok: Boolean, error: String?) {
      main.post {
        val job = jobs.remove(id) ?: return@post
        try {
          if (ok) job.complete() else job.fail(error ?: "Couldn't print")
        } catch (e: Throwable) {
          Log.w("WinLink", "print job: ${e.message}")
        }
      }
    }
  }

  override fun onCreatePrinterDiscoverySession(): PrinterDiscoverySession = Session()

  inner class Session : PrinterDiscoverySession() {
    private val tracking = mutableSetOf<String>()        // chosen in the Print screen: keep its details
    private fun info(id: String, name: String, withCaps: Boolean): PrinterInfo {
      val pid: PrinterId = generatePrinterId(id)
      val b = PrinterInfo.Builder(pid, name, PrinterInfo.STATUS_IDLE)
      if (withCaps) {
        b.setCapabilities(PrinterCapabilitiesInfo.Builder(pid)
          .addMediaSize(PrintAttributes.MediaSize.ISO_A4, true)
          .addMediaSize(PrintAttributes.MediaSize.NA_LETTER, false)
          .addMediaSize(PrintAttributes.MediaSize.NA_LEGAL, false)
          .addMediaSize(PrintAttributes.MediaSize.ISO_A5, false)
          .addResolution(PrintAttributes.Resolution("300", "300 dpi", 300, 300), true)
          .setColorModes(PrintAttributes.COLOR_MODE_COLOR or PrintAttributes.COLOR_MODE_MONOCHROME,
            PrintAttributes.COLOR_MODE_COLOR)
          .setMinMargins(PrintAttributes.Margins.NO_MARGINS)
          .build())
      }
      return b.build()
    }

    /** Show the current printers, take away those gone. */
    fun push() {
      val now = shared
      val ids = now.map { generatePrinterId(it.first) }.toSet()
      removePrinters(getPrinters().map { it.id }.filter { it !in ids })
      addPrinters(now.map { info(it.first, it.second, it.first in tracking) })
    }

    override fun onStartPrinterDiscovery(priorityList: MutableList<PrinterId>) {
      sessions.add(this)
      push()
    }

    override fun onStopPrinterDiscovery() {}
    override fun onValidatePrinters(printerIds: MutableList<PrinterId>) {}

    override fun onStartPrinterStateTracking(printerId: PrinterId) {
      val p = shared.firstOrNull { it.first == printerId.localId } ?: return
      tracking.add(p.first)
      addPrinters(listOf(info(p.first, p.second, true)))           // chosen: now say what it can do
    }

    override fun onStopPrinterStateTracking(printerId: PrinterId) {
      tracking.remove(printerId.localId)
    }

    override fun onDestroy() {
      sessions.remove(this)
    }
  }

  override fun onPrintJobQueued(job: PrintJob) {
    val id = job.id.toString()
    val target = job.info.printerId?.localId ?: ""
    val doc = job.document
    try {
      job.start()
      val dir = File(cacheDir, "winlink-print").apply { mkdirs() }
      dir.listFiles()?.filter { System.currentTimeMillis() - it.lastModified() > 3600_000 }?.forEach { it.delete() }
      val name = (doc.info.name.ifBlank { "document" }).replace(Regex("[/\\\\]"), "_").take(100)
      val out = File(dir, "${job.id.hashCode().toUInt()}-${if (name.endsWith(".pdf", true)) name else "$name.pdf"}")
      doc.data?.use { pfd ->
        android.os.ParcelFileDescriptor.AutoCloseInputStream(pfd).use { input ->
          out.outputStream().use { input.copyTo(it) }
        }
      } ?: throw IllegalStateException("Android gave no document")
      val (computer, printer) = target.split("\n", limit = 2).let { it[0] to it.getOrElse(1) { "" } }
      jobs[id] = job
      val sent = Bridge.send("onPrintJob", mapOf("id" to id, "computer" to computer, "printer" to printer,
        "path" to out.absolutePath, "name" to out.name.substringAfter('-'), "copies" to job.info.copies))
      if (!sent) finished(id, false, "Open WinLink, then print again")
    } catch (e: Throwable) {
      jobs.remove(id)
      try { job.fail(e.message ?: "Couldn't print") } catch (e: Throwable) {}
    }
  }

  override fun onRequestCancelPrintJob(job: PrintJob) {
    jobs.remove(job.id.toString())
    try { job.cancel() } catch (e: Throwable) {}
  }
}
