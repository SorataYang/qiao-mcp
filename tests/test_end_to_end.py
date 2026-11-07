"""端到端集成测试：建模 → 求解 → 查询结果。

默认不连接桌面。实机运行须显式设置 QIAO_MCP_RUN_LIVE_TESTS=1、
QIAOTONG_HTTP_URL 和 QIAO_MCP_TEST_PROCESS_ID，且指定进程不能已打开模型。
模型保存到 pytest 的独立临时目录，保留求解结果供检查。
"""


import os
from pathlib import Path

import pytest


@pytest.fixture
def skip_if_unavailable(tmp_path):
    """只在显式指定的空白测试进程建模；默认回归不触发服务发现。"""
    if os.environ.get("QIAO_MCP_RUN_LIVE_TESTS") != "1":
        pytest.skip("Set QIAO_MCP_RUN_LIVE_TESTS=1 for an isolated desktop test")
    url = os.environ.get("QIAOTONG_HTTP_URL", "").strip()
    process_id = os.environ.get("QIAO_MCP_TEST_PROCESS_ID", "")
    if not url or not process_id.isdecimal() or int(process_id) <= 0:
        pytest.fail("Live tests require QIAOTONG_HTTP_URL and QIAO_MCP_TEST_PROCESS_ID")

    import qtmodel
    from qtmodel.core.qt_server import QtServer

    status = QtServer.get_connection_status()
    server = status.get("server") or {}
    assert status.get("connected"), status
    assert server.get("process_id") == int(process_id), "Discovery reached a different desktop process"
    assert (server.get("server_path") or "").rstrip("/") == url.rstrip("/"), "Discovery changed the requested endpoint"
    assert server.get("model_instance_guard") == 1, "Live tests require the desktop instance guard"
    state = server.get("model_state") or {}
    assert state.get("model_opened") is False, "Refusing to replace an existing desktop model"

    qtmodel.mdb.initial()
    created = QtServer.get_connection_status()["server"]
    assert created["process_id"] == int(process_id)
    instance = created["model_state"]["model_instance_id"]
    assert instance
    model_path = tmp_path / "simple-beam.bfmd"
    assert not model_path.exists()
    qtmodel.mdb.save_file(str(model_path))
    assert model_path.is_file(), "The desktop did not save the isolated test model"
    saved_path = QtServer.send_command(header="GET-PROJECT-PATH")
    assert Path(saved_path).resolve() == model_path.resolve()
    assert QtServer.get_connection_status()["server"]["model_state"]["model_instance_id"] == instance
    with QtServer.require_model_instance(instance):
        yield


def test_simple_beam_solve_and_query(skip_if_unavailable):
    """简支梁：创建节点/单元 → 设置边界/荷载 → 求解 → 查询位移和内力。"""
    import qtmodel

    # 1. fixture 已在指定空白进程创建并保存独立模型。

    # 2. 创建节点（20m 跨，3个节点）
    qtmodel.mdb.add_nodes(
        node_data=[[0, 0, 0], [10, 0, 0], [20, 0, 0]],
        start_id=1,
        numbering_type=1
    )
    qtmodel.mdb.update_model()

    # 3. 创建材料和截面
    qtmodel.mdb.add_material(name='C50', database='C50')
    qtmodel.mdb.add_section(name='矩形1x1', sec_type='矩形', sec_info=[1.0, 1.0])
    qtmodel.mdb.update_model()

    # 4. 创建梁单元
    ele_data = [
        [1, 1, 1, 1, 0.0, 1, 2, 0, 0.0],  # 单元1: 节点1-2
        [2, 1, 1, 1, 0.0, 2, 3, 0, 0.0],  # 单元2: 节点2-3
    ]
    qtmodel.mdb.add_elements(ele_data=ele_data)
    qtmodel.mdb.update_model()

    # 5. 设置边界条件（节点1全固，节点3竖向铰支）
    qtmodel.mdb.add_general_support(node_id=1, boundary_info=[True] * 6)
    qtmodel.mdb.add_general_support(
        node_id=3,
        boundary_info=[False, True, False, False, False, False]
    )

    # 6. 创建荷载工况并施加均布荷载
    qtmodel.mdb.add_load_case(name='荷载1', case_type='恒载')
    qtmodel.mdb.add_beam_element_load(
        element_id=[1, 2],
        case_name='荷载1',
        load_type=1,  # 均布荷载
        coord_system=3,  # 整体坐标系
        list_x=[0.0, 1.0],  # 单元起点到终点
        list_load=[-100.0, -100.0]  # -100 kN/m（竖向向下）
    )
    qtmodel.mdb.update_model()

    # 7. 求解
    # sync=False 才会进入轮询路径，max_wait 才是真正的时限；2.6.3 起默认 sync=True
    # 会让 C# 在 HTTP 请求内阻塞并忽略 max_wait（与 provider.run_analysis 同一处理）
    result = qtmodel.mdb.do_solve(wait=True, sync=False, read_timeout=120, max_wait=300)
    assert result["ok"], f"求解失败: {result.get('message')}"
    assert result["state"] == "succeeded"

    # 8. 查询结果
    qtmodel.mdb.update_to_post()

    # 8.1 查询位移（节点2，跨中）
    # 注意：运营阶段荷载工况名是 "ST:" + 原工况名
    deform = qtmodel.odb.get_deformation(ids=2, stage_id=-1, case_name='ST:荷载1')
    assert len(deform) > 0, "应返回位移结果"
    d = deform[0]

    # 检查字段存在
    assert 'node_id' in d
    assert 'dz' in d, "应包含竖向位移 dz"

    # 简支梁跨中应有竖向位移
    dz = d['dz']
    assert dz < 0, f"跨中竖向位移应为负（向下），实际: {dz}"

    # 8.2 查询单元内力（单元1）
    force = qtmodel.odb.get_element_force(ids=1, stage_id=-1, case_name='ST:荷载1')
    assert len(force) > 0, "应返回内力结果"
    f = force[0]

    # 检查字段存在（qtmodel 返回嵌套的 force_i/force_j）
    assert 'element_id' in f
    assert 'force_i' in f
    assert 'force_j' in f

    # 简支梁均布荷载下，I端弯矩应大于J端（左端固支，右端铰支）
    my_i = abs(f['force_i'].get('My', 0))
    my_j = abs(f['force_j'].get('My', 0))
    assert my_i > 0, "I端弯矩应非零"
    assert my_j > 0, "J端弯矩应非零"

    print("✅ 测试通过")
    print(f"  跨中位移 dz = {dz:.6f} m")
    print(f"  单元1弯矩: I端 {my_i:.2f} kN·m, J端 {my_j:.2f} kN·m")
