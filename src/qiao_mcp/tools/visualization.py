"""
MCP Tools for visualization — screenshots and result plots.
可视化工具：模型截图与结果云图
"""

import os
from typing import Any, Literal

from mcp.server.mcpserver import Image, MCPServer

from qiao_mcp.providers import BridgeProvider
from qiao_mcp.tools.envelope import ToolError, ToolInputError
from qiao_mcp.tools.schemas import PlotResultKind, PositiveInteger, ViewAngle, ViewSelection

# Default output directory for images (图片默认保存目录)
DEFAULT_IMAGE_DIR = os.path.join(os.path.expanduser("~"), "qiao_mcp_images")


def _ensure_dir(path: str) -> str:
    """Ensure image directory exists and return it."""
    os.makedirs(path, exist_ok=True)
    return path


# QiaoTong 软件内置视图预设编号（odb.set_view_direction 的 direction 参数）
_VIEW_PRESETS = {
    "iso": 1,      # 空间视图1
    "front": 2,    # 前视图
    "side": 4,     # 左视图
    "top": 5,      # 顶视图
    "right": 6,    # 右视图
    "back": 8,     # 后视图
    "bottom": 10,  # 底视图
}


def register_visualization_tools(mcp: MCPServer, provider: BridgeProvider):
    """Register visualization MCP tools."""

    @mcp.tool(structured_output=False)
    def save_model_screenshot(
        file_path: str = "",
        view_angle: ViewAngle = "iso",
        return_image: bool = True,
    ) -> str | Image:
        """
        Capture a screenshot of the current bridge model view (截取桥梁模型视图).

        By default returns the image itself so it can be viewed directly.
        默认直接返回图像内容，可在客户端预览。

        Use to inspect the current model visually. For a requested result contour
        use plot_analysis_result; save_model_file saves the editable model instead.
        A connected QiaoTong desktop view is required, but no analysis is started.

        A preset changes the desktop camera; view_angle="current" keeps it.
        If setting a valid preset fails, the current view is still captured and
        the response is text with a warning instead of image content. PNG bytes
        are retrieved from QiaoTong and written on the MCP host. An existing path
        is overwritten; the default is ~/qiao_mcp_images/model_view.png.
        return_image=False returns a saved-path message without inline image data.
        (相机预设失败时仍截当前视图并文字提示；文件保存于 MCP 主机，已有同名 PNG 会覆盖。)

        Args:
            file_path: PNG path on the MCP host (not the controlled Windows host).
                       Empty uses the local default directory. Image bytes are
                       retrieved from QiaoTong (MCP所在电脑的路径，空值使用本机默认目录)
            view_angle: View preset (视角预设): 'iso'(空间视图), 'front'(前视),
                'side'(左视), 'top'(俯视), 'right'(右视), 'back'(后视), 'bottom'(仰视),
                or 'current' to keep the current view (保持当前视角)
            return_image: Return the PNG as viewable image content; if False, return
                          only the saved path (是否直接返回图像内容，否则仅返回路径)
        """
        try:
            if not file_path:
                _ensure_dir(DEFAULT_IMAGE_DIR)
                file_path = os.path.join(DEFAULT_IMAGE_DIR, "model_view.png")
            file_path = os.path.expanduser(file_path)

            warning = ""
            if view_angle != "current":
                if view_angle not in _VIEW_PRESETS:
                    valid = ", ".join(_VIEW_PRESETS)
                    raise ToolInputError(f"Unknown view_angle '{view_angle}'. Valid: {valid}, current")
                try:
                    provider.set_view_direction(direction=_VIEW_PRESETS[view_angle])
                except Exception as e:
                    warning = f" (WARNING: view preset failed, used current view — 视角设置失败: {e})"

            provider.save_model_image(file_path=file_path)

            if return_image and not warning and os.path.exists(file_path):
                # 直接返回图像内容，便于模型/客户端查看
                return Image(path=file_path)
            return f"Screenshot saved to: {file_path} (截图已保存){warning}"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error saving screenshot (保存截图失败): {e}") from e

    @mcp.tool(structured_output=False)
    def plot_analysis_result(
        result_type: PlotResultKind,
        stage_id: int = -1,
        case_name: str = "",
        component: str | int = "",
        file_path: str = "",
        return_image: bool = True,
        mode: PositiveInteger = 1,
        mode_kind: Literal[1, 2] = 1,
    ) -> str | Image:
        """
        Generate an analysis result contour plot (生成分析结果云图).

        By default returns the plot image itself for direct viewing.
        默认直接返回云图图像内容，可在客户端预览。

        Rendering changes the desktop result view and writes a PNG on the MCP
        host, replacing an existing file at the selected path. It does not run
        analysis or replace the editable model file. Use save_model_screenshot
        to capture the current model view without requesting a result contour.
        (修改结果视图并保存 PNG，同名文件会覆盖；不求解，也不替代原生模型文件。)

        Modal plots first read the selected mode. Missing or unreadable modal
        data stops the request before rendering, because some desktop builds
        can crash when asked to plot unavailable modes (振型数据不可读时不执行绘图).

        Args:
            result_type: Result type (结果类型):
                'displacement'(位移), 'reaction'(反力),
                'beam_force'(梁内力), 'beam_stress'(梁应力),
                'truss_force'(杆内力), 'truss_stress'(杆应力),
                'plate_force'(板内力), 'plate_stress'(板应力),
                'modal'(振型)
            stage_id: For non-modal plots: -1=operation, 0=envelope, n=stage n.
                Keep -1 for modal plots, which use mode/mode_kind (振型图不使用阶段号)
            case_name: Verified native case identifier for a non-modal plot;
                empty keeps the SDK default (原生工况标识，振型图留空)
            component: Native integer component ID or name. Displacement: dx/dy/dz
                (also ux/uy/uz), rx/ry/rz. Reaction and beam force: fx/fy/fz/mx/my/mz;
                reaction also fxyz/mxyz. Truss force: n/fx/fy/fz. Plate: fxx/fyy/fxy/
                mxx/myy/mxy. Beam stress: axial/mz/my/envelope/upper_left/upper_right/
                lower_right/lower_left. Empty uses default; truss_stress and modal
                must leave it empty (分量按结果类型映射，杆应力和振型不接收此参数)
            file_path: PNG output path on the MCP host. Empty uses its default
                directory (MCP所在电脑的图片路径，空值使用本机默认目录)
            return_image: Return the PNG as viewable image content; if False, return
                          only the saved path (是否直接返回图像内容，否则仅返回路径)
            mode: Modal order, positive integer; only for result_type='modal' (模态阶次)
            mode_kind: Modal family: 1=vibration, 2=buckling; only for modal plots (1自振、2屈曲)
        """
        try:
            if not file_path:
                _ensure_dir(DEFAULT_IMAGE_DIR)
                file_path = os.path.join(
                    DEFAULT_IMAGE_DIR, f"result_{result_type}_stage{stage_id}.png"
                )
            file_path = os.path.expanduser(file_path)

            kwargs: dict[str, Any] = {"stage_id": stage_id, "mode": mode, "mode_kind": mode_kind}
            if case_name:
                kwargs["case_name"] = case_name
            if component != "":
                kwargs["component"] = component

            provider.plot_result(
                result_type=result_type, file_path=file_path, **kwargs
            )
            if return_image and os.path.exists(file_path):
                return Image(path=file_path)
            return f"Result plot saved to: {file_path} (结果云图已保存)"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error plotting result (生成结果云图失败): {e}") from e

    @mcp.tool()
    def set_view_angle(
        angle_preset: ViewSelection = "iso",
        horizontal: float | None = None,
        vertical: float | None = None,
    ) -> str:
        """
        Set the 3D view angle of the bridge model (设置三维视角).

        Use a named preset for a standard orthographic or isometric view. Use
        angle_preset="custom" when an exact horizontal/vertical rotation in degrees
        is needed; at least one angle must be supplied, and an omitted companion
        angle becomes zero. Presets ignore both numeric angle arguments.

        Changes the QiaoTong camera without changing node coordinates, section
        orientation or analysis settings. For drawing styles use set_render; for
        labels use display_ids; save_model_screenshot captures the resulting view.
        Requires a connected desktop view and returns a confirmation, not an image.
        (只改变相机；custom 至少给一个角度，另一个省略时为零，预设模式忽略数值角度。)

        Args:
            angle_preset: View preset (视角预设): 'iso'(空间视图), 'front'(前视图),
                'side'(左视图), 'top'(俯视图), 'right'(右视图), 'back'(后视图),
                'bottom'(仰视图). Set to 'custom' to use horizontal/vertical rotation.
            horizontal: Horizontal rotation in degrees, for 'custom' (水平旋转角，度)
            vertical: Vertical rotation in degrees, for 'custom' (垂直旋转角，度)
        """
        try:
            if angle_preset == "custom":
                if horizontal is None and vertical is None:
                    raise ToolInputError("custom preset requires horizontal/vertical degrees (custom 需给出旋转角度)")
                provider.set_view_direction(
                    horizontal_degree=horizontal or 0, vertical_degree=vertical or 0
                )
                return (
                    f"View rotated to horizontal={horizontal or 0}°, vertical={vertical or 0}° "
                    f"(视角已设置)"
                )
            if angle_preset not in _VIEW_PRESETS:
                valid = ", ".join(_VIEW_PRESETS)
                raise ToolInputError(f"Unknown preset '{angle_preset}'. Use: {valid}, or custom")
            provider.set_view_direction(direction=_VIEW_PRESETS[angle_preset])
            return f"View angle set to {angle_preset} (视角已设置)"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error setting view angle (设置视角失败): {e}") from e

    @mcp.tool()
    def display_ids(
        node_id: bool = False,
        element_id: bool = False,
    ) -> str:
        """
        Toggle the display of node and element IDs (开关节点和单元编号显示).

        Use while inspecting connectivity or before save_model_screenshot.
        This changes visible labels, not identifiers: update_node_id and
        update_element_id renumber entities, while set_view_angle changes the camera.

        Both booleans are applied on every call. Omitting either uses False and
        hides that label family; an omitted flag does not retain its previous
        state. The two display settings are sent sequentially to the desktop.
        Requires a connected view and returns a confirmation, without producing
        an image or changing geometry or analysis results.
        (省略的开关按 False 隐藏；只控制标签显示，不修改真实编号。)

        Args:
            node_id: True to show node IDs, False to hide (显示节点号)
            element_id: True to show element IDs, False to hide (显示单元号)
        """
        try:
            provider.display_node_id(show_id=node_id)
            provider.display_element_id(show_id=element_id)
            return "Successfully updated ID display settings (成功更新编号显示设置)"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error updating ID display (更新编号显示失败): {e}") from e

    @mcp.tool()
    def activate_structure(
        node_ids: list[int] | None = None,
        element_ids: list[int] | None = None,
    ) -> str:
        """
        Show only the given nodes/elements in the view, hiding all others
        (仅在视图中激活显示指定节点/单元，其余隐藏).

        Display-only: changes what is drawn, not model data or results.
        Call reset_display to bring the full model back afterwards.
        (纯显示操作，不改模型或计算结果；用完调 reset_display 恢复全图。)

        When to use: isolate a subregion before a screenshot; prefer this
        over re-reading the model when you only need a visual check.
        (截图前隔离局部时用；只需目视检查时用它，而非重新读模型。)

        The SDK treats an omitted node selection as unrestricted; leaving
        both selections empty restores all structure. Returns a confirmation,
        not the list of visible objects. Use reset_display for the explicit
        full-view action. (两类选择均为空会恢复全显，返回确认而非可见对象清单。)

        Args:
            node_ids: Node IDs to display; None leaves nodes unrestricted
                      (要显示的节点号，None 不限定节点)
            element_ids: Element IDs to display; both selections empty restore
                         all structure (要显示的单元号，两类选择均为空则全显)
        """
        try:
            kwargs: dict[str, Any] = {}
            if node_ids is not None:
                kwargs["node_ids"] = node_ids
            if element_ids is not None:
                kwargs["element_ids"] = element_ids
            provider.activate_structure(**kwargs)
            return "Successfully activated selected structure (成功激活选中结构)"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error activating structure (激活结构失败): {e}") from e

    @mcp.tool()
    def set_render(flag: bool = True) -> str:
        """
        Set solid rendering or wireframe display for the current model view
        (设置当前模型的实体渲染或线框显示).

        Display-only: affects how the model is drawn, not model data or
        results. Pair with save_model_screenshot for solid-shaded captures.
        (纯显示操作，不改模型或结果；配合 save_model_screenshot 出实体图。)

        flag selects the requested state; it does not invert the current mode.
        Omitting it explicitly chooses solid rendering. For camera direction use
        set_view_angle; display_ids controls labels, and plot_analysis_result
        chooses result contours. Requires a connected desktop view and returns
        a confirmation without capturing an image or saving a model file.
        (开关值指定目标状态，不是反转当前状态；省略即开启实体渲染。)

        Args:
            flag: True for rendered view, False for wireframe (是否渲染)
        """
        try:
            provider.set_render(flag=flag)
            return f"Successfully set render mode to {flag} (成功设置渲染模式)"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error setting render mode (设置渲染模式失败): {e}") from e

    @mcp.tool()
    def reset_display() -> str:
        """
        Restore the default full-model view (恢复默认显示/全显).

        Display-only: undoes view filters such as activate_structure and
        brings every node/element back into view. Does not change model
        data or results.
        (纯显示操作：撤销 activate_structure 等视图过滤、恢复显示所有节点/单元；不改模型或结果。)

        Use set_view_angle for camera direction, set_render for rendering, or
        switch_display_stage/change_construct_stage for a particular stage.
        Returns a confirmation (视角、渲染和阶段选择分别使用对应工具，本调用返回确认).
        """
        try:
            provider.reset_display()
            return "Successfully reset display (成功恢复默认显示)"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error resetting display (恢复默认显示失败): {e}") from e

    @mcp.tool()
    def set_unit(unit_force: str = "KN", unit_length: str = "MM") -> str:
        """
        Set the force/length units used for display and reporting
        (设置显示与报告所用的力/长度单位).

        Display setting only: it changes the units values are shown in and
        does NOT rescale model geometry, section properties, or stored data.
        Set it before taking screenshots or reading displayed quantities.
        (仅显示设置：只改数值显示单位，不缩放模型几何/截面特性/已存数据；读数或截图前先设好。)

        Both arguments are sent each time. Omitting one uses its KN or MM default,
        not the previously selected unit. Use tokens accepted by the target
        desktop; unsupported units are reported by the bridge. This setting does
        not change another tool's documented fixed input units or convert already
        retrieved numeric results. Returns a confirmation of the requested pair;
        rendering and screenshots remain separate operations.
        (两项每次都提交，省略项采用 KN/MM；不改变其他工具的固定输入单位，也不换算已返回数据。)

        Args:
            unit_force: Force unit (力单位, 例如: KN, N, TONF)
            unit_length: Length unit (长度单位, 例如: M, MM, CM)
        """
        try:
            provider.set_unit(unit_force=unit_force, unit_length=unit_length)
            return f"Successfully set unit to {unit_force}-{unit_length} (成功设置单位)"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error setting unit (设置单位失败): {e}") from e

    @mcp.tool()
    def change_construct_stage(stage: int = 0) -> str:
        """
        Select the displayed construction stage BY INDEX in preprocessing
        (在前处理按阶段号切换当前窗口显示的施工阶段).

        Requires an open model in preprocessing, although the SDK method is
        under odb. Solving and postprocessing are rejected. This changes only
        the display; it does not start analysis, delete results, or switch the
        application into preprocessing. Use get_analysis_results to query
        computed stage results.

        switch_display_stage selects the modeling display by stage NAME;
        this tool selects it by integer INDEX. Passing a stage name fails.

        (须已打开模型且处于前处理；求解中和后处理拒绝执行。只切换显示，不重新求解、
        不删除结果、不自动切换处理状态。switch_display_stage 按阶段名选择，本工具
        按整数阶段号选择；查询计算结果使用 get_analysis_results。)

        Args:
            stage: Stage number — 0 = the base model (not the completed-bridge
                   stage), a positive integer = that construction stage
                   (施工阶段号：0 为基本模型（不是成桥阶段），正整数为对应施工阶段)
        """
        try:
            provider.change_construct_stage(stage=stage)
            return f"Successfully changed to stage {stage} (成功切换施工阶段)"
        except ToolError:
            raise  # 保留 ToolError/ToolInputError 的原始类型与消息
        except Exception as e:
            raise ToolError(f"Error changing construct stage (切换施工阶段失败): {e}") from e
