package com.zhibai.videovoice

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.lifecycle.ViewModelProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.zhibai.videovoice.domain.Model
import com.zhibai.videovoice.network.Pairing
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class StudioUiTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()

    private fun tap(text: String) {
        ui.waitUntil(5_000) { ui.onNodeWithText(text).isDisplayed() }
        ui.onNodeWithText(text).performClick()
    }
    private fun visible(text: String) = ui.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty()
    private fun await(text: String) = ui.waitUntil(90_000) { visible(text) }

    private fun studio(): StudioViewModel {
        ui.waitUntil(15_000) { !visible("正在打开工作室") }
        return ui.runOnIdle { ViewModelProvider(ui.activity)[StudioViewModel::class.java] }
    }

    private fun selectKokoro() {
        val vm = studio()
        assumeTrue(Model.SMALL in vm.inventory.installed)
        ui.runOnIdle { vm.chooseModel(Model.SMALL) }
    }

    @Test fun appCheckIsSeparateFromModelCheckAndChangingRoutesDoesNotDownload() {
        val vm = studio()
        val initial = vm.inventory
        val route = vm.route
        tap("关于")
        ui.onNodeWithText("检查应用更新").assertIsDisplayed()
        ui.onNodeWithText("检查模型更新").assertDoesNotExist()
        ui.onNodeWithContentDescription("关闭").performClick()
        tap(if (vm.selectedModel == null) "选择模型" else "模型管理")
        ui.onNodeWithText("检查模型更新").assertIsDisplayed()
        ui.onNodeWithText("检查应用更新").assertDoesNotExist()
        tap("下载线路")
        tap(if (route.title == "镜像 2") "镜像 1" else "镜像 2")
        ui.runOnIdle {
            org.junit.Assert.assertNotEquals(route, vm.route)
            org.junit.Assert.assertEquals(initial, vm.inventory)
            org.junit.Assert.assertNull(vm.work)
            org.junit.Assert.assertEquals("", vm.appStatus)
            vm.chooseRoute(route)
        }
    }

    @Test fun browsingCatalogAndDecliningDownloadDoesNotInstallAnything() {
        val vm = studio()
        val before = vm.inventory
        tap(if (vm.selectedModel == null) "选择模型" else "模型管理")
        tap("千问 0.6B")
        fun card(model: Model) = ui.onNode(hasText(model.title) and !hasClickAction()).assertExists()
        card(Model.CLONE)
        card(Model.QWEN)
        tap("千问 1.7B")
        card(Model.CLONE17)
        card(Model.QWEN17)
        ui.onNodeWithText(Model.QWEN.title).assertDoesNotExist()
        if (before.installed.isEmpty() && before.partial.isEmpty()) {
            ui.onAllNodesWithText("下载").onFirst().performScrollTo().performClick()
            await("确认下载")
            tap("取消")
        }
        tap("Kokoro / Melo")
        card(Model.FULL)
        card(Model.SMALL)
        card(Model.MELO)
        if (before.installed.isEmpty() && before.partial.isEmpty()) {
            ui.onAllNodesWithText("下载").onFirst().performScrollTo().performClick()
            await("确认下载")
            tap("取消")
            ui.onNodeWithText("确认下载").assertDoesNotExist()
        }
        ui.onNodeWithContentDescription("关闭").performClick()
        ui.runOnIdle { org.junit.Assert.assertEquals(before, vm.inventory) }
    }

    // Use a disposable emulator with a fresh desktop pairing code.
    @Test fun manualPairAndSwitchBackToLocal() {
        val arg = InstrumentationRegistry.getArguments().getString("vvLan")
        assumeTrue(arg != null)
        val info = Pairing.scan(requireNotNull(arg))
        val vm = studio()
        val before = vm.inventory
        ui.onNodeWithTag("editor").performTextReplacement("你好，欢迎使用。")
        tap("PC 计算")
        await("扫码配对")
        fun field(label: String, value: String) {
            ui.onNode(hasSetTextAction() and hasText(label)).performTextReplacement(value)
        }
        field("电脑 IP 地址", info.host)
        field("8 位校验码", info.pin.take(8))
        field("6 位配对码", info.code)
        ui.onNodeWithText("配对并使用电脑").performScrollTo().performClick()
        await(Model.QWEN17.title)
        ui.onNodeWithText(Model.QWEN17.title).performScrollTo().performClick()
        ui.runOnIdle { check(vm.usePc && vm.selectedModel == Model.QWEN17) }
        tap("生成配音")
        await("导出作品")
        ui.onNodeWithText("本机").performScrollTo().performClick()
        ui.runOnIdle {
            check(!vm.usePc && before == vm.inventory)
            check(vm.history.first().script.text == "你好，欢迎使用。")
            vm.disconnectPc()
        }
        ui.onNodeWithText("导出作品").assertExists()
    }

    @Test fun mixVoicesSaveThenRestore() {
        selectKokoro()
        ui.onNodeWithTag("editor").performTextClearance()
        ui.onNodeWithTag("editor").performTextReplacement("你好。银行。")
        tap("逐句调整")
        ui.onNodeWithContentDescription("编辑第 2 句").performClick()
        tap("指定音色")
        tap("男声 (45)")
        tap("男声 01")
        ui.onNode(hasSetTextAction()).performTextReplacement("银航。")
        tap("保存修改")
        ui.onNodeWithText("男声 01  ·  读作 银航。").assertExists()
        tap("试听首句")
        await("片段试听")
        ui.onNodeWithContentDescription("关闭试听").performClick()
        tap("生成配音")
        await("导出作品")
        tap("导出作品")
        tap("MP3 音频")
        ui.onNodeWithText("保存到文件").assertIsDisplayed()
        ui.onNodeWithContentDescription("关闭").performClick()
        tap("清空")
        ui.onNode(hasText("清空") and hasAnyAncestor(isDialog())).performClick()
        tap("作品")
        ui.onAllNodesWithText("你好。").onFirst().performClick()
        await("导出作品")
        tap("逐句调整")
        ui.onNodeWithText("男声 01  ·  读作 银航。").assertExists()
        ui.activityRule.scenario.recreate()
        await("导出作品")
        ui.onNodeWithText("男声 01  ·  读作 银航。").assertExists()
    }

    @Test fun cancelReturnsToEditableScript() {
        selectKokoro()
        val text = "这是一条取消测试文案。".repeat(12)
        ui.onNodeWithTag("editor").performTextReplacement(text)
        tap("生成配音")
        await("取消")
        tap("取消")
        ui.waitUntil(90_000) { ui.onAllNodes(isDialog()).fetchSemanticsNodes().isEmpty() }
        ui.onNodeWithTag("editor").assertTextEquals(text)
        ui.onNodeWithText("生成配音").assertIsDisplayed()
        ui.onNodeWithText("导出作品").assertDoesNotExist()
    }
}
