package expo.modules.winlinkmoonlight

import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

/** In a build without Moonlight's source. */
class WinlinkMoonlightModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("WinlinkMoonlight")
    Events("onClosed")
    Function("available") { false }
  }
}
