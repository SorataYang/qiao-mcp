"""
MCP Tools for visualization — screenshots, result contour plots, and camera control.
可视化工具：模型截图、结果云图与三维视角控制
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


def register_visualization_tools(mcp: MCPServer, provider: BridgeProvider) -> None:
    """Register core visualization MCP tools."""

    @mcp.tool(structured_output=False)
    def save_model_screenshot(
        file_path: str = "",
        view_angle: ViewAngle = "iso",
        return_image: bool = True,
    ) -> str | Image:
        """
        Capture a screenshot of the current bridge model view (截取桥梁模型视图).

        By default returns the image itself so multimodal models can visually
        inspect geometry, supports, and staging directly.
        默认直接返回图像内容，便于视觉自检。

        A preset changes the desktop camera; view_angle="current" keeps it.
        If setting a valid preset fails, the current view is still captured and
        the response is text with a warning instead of image content. PNG bytes
        are retrieved from QiaoTong and written on the MCP host. An existing path
        is overwritten; the default is ~/qiao_mcp_images/model_view.png.
        return_image=False returns a saved-path message without inline image data.

        Args:
            file_path: PNG path on the MCP host (not the controlled Windows host).
                       Empty uses the local default directory (MCP所在电脑的路径，空值使用本机默认目录)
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
                return Image(path=file_path)
            return f"Screenshot saved to: {file_path} (截图已保存){warning}"
        except ToolError:
            raise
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
        analysis or replace the editable model file. Modal plots verify modal
        data readability before requesting the render.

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
            raise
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

        Changes the QiaoTong camera without changing geometry or analysis settings.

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
            raise
        except Exception as e:
            raise ToolError(f"Error setting view angle (设置视角失败): {e}") from e
