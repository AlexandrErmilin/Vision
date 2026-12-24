import sys
import shutil
import tempfile
import os
os.environ.setdefault("VISION_DISABLE_AUTO_UPDATE", "1")
os.environ.setdefault("VISION_DISABLE_UI_STATE", "1")
os.environ.setdefault("VISION_DISABLE_NETWORK_TILES", "1")
from pathlib import Path
import numpy as np
import pandas as pd
import laspy
import cv2
import pyvista as pv

from PyQt6 import QtWidgets, QtCore, QtGui

from attribute_model import ProjectDataManager, TreeTableModel, CLASS_CONFIG
from point_cloud_viewer import PointCloudViewer
from species_data import COMMON_SPECIES, STATUS_CHOICES


def create_mock_tree_las(file_path: Path, center_x=412300.0, center_y=6123450.0, z_base=150.0, height=12.0):
    file_path.parent.mkdir(parents=True, exist_ok=True)
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.offsets = [center_x, center_y, z_base]
    header.scales = [0.001, 0.001, 0.001]
    
    n_pts = 300
    z = np.linspace(z_base, z_base + height, n_pts)
    angles = np.random.uniform(0, 2 * np.pi, n_pts)
    r = 0.3
    x = center_x + r * np.cos(angles)
    y = center_y + r * np.sin(angles)
    
    las = laspy.LasData(header)
    las.x = x
    las.y = y
    las.z = z
    las.intensity = np.random.randint(50, 255, n_pts, dtype=np.uint16)
    las.write(str(file_path))


def run_vision_tests():
    test_dir = Path(tempfile.mkdtemp(prefix="vision_test_"))
    print(f"Running Vision tests in: {test_dir}")
    try:
        # 1. Create a mock project structure
        proj_dir = test_dir / "Test_Scene_01"
        proj_dir.mkdir()

        # Folders t, b
        create_mock_tree_las(proj_dir / "t" / "t_0001.las", height=14.0)
        create_mock_tree_las(proj_dir / "t" / "t_0002.las", height=8.5)
        create_mock_tree_las(proj_dir / "b" / "b_0001.las", height=2.2)

        # Folder photos with multiple photos for t_0001 and one for t_0002
        photos_t = proj_dir / "photos" / "t"
        photos_t.mkdir(parents=True)
        
        img1 = np.full((100, 100, 3), 120, dtype=np.uint8)
        img2 = np.full((100, 100, 3), 160, dtype=np.uint8)
        cv2.imwrite(str(photos_t / "t_0001.jpg"), img1)
        cv2.imwrite(str(photos_t / "t_0001.01.jpg"), img2)
        cv2.imwrite(str(photos_t / "t_0002.jpg"), img1)

        # Tables (CSV and XLSX)
        rows = [
            {'FileName': 't_0001.las', 'LifeForm': 'Дерево', 'Species': 'Берёза', 'Diam_cm': 24.0, 'Height_m': 14.0, 'Crown_Area_m2': 18.5, 'Status': 'Хорошее', 'photos': 'photos/t/t_0001.jpg; photos/t/t_0001.01.jpg'},
            {'FileName': 't_0002.las', 'LifeForm': 'Дерево', 'Species': 'Сосна', 'Diam_cm': 18.0, 'Height_m': 8.5, 'Crown_Area_m2': 12.0, 'Status': 'Удовлетворительное', 'photos': 'photos/t/t_0002.jpg'},
            {'FileName': 'b_0001.las', 'LifeForm': 'Кустарник', 'Species': 'Сирень', 'Diam_cm': 0.0, 'Height_m': 2.2, 'Crown_Area_m2': 4.5, 'Status': 'Хорошее', 'photos': ''},
        ]
        df = pd.DataFrame(rows)
        df.to_csv(proj_dir / "Test_Scene_01_Tree_WGS.csv", index=False, encoding='utf-8-sig')
        df.to_excel(proj_dir / "Test_Scene_01_Tree_WGS.xlsx", sheet_name='Tree', index=False)

        # 2. Test ProjectDataManager
        dm = ProjectDataManager(proj_dir)
        assert len(dm.df) == 3, f"Expected 3 rows, got {len(dm.df)}"
        print("[Pass] ProjectDataManager loaded table with 3 rows.")

        # Test LAS resolution
        las_p1 = dm.get_las_path_for_row(dm.df.iloc[0].to_dict())
        assert las_p1 is not None and las_p1.name == "t_0001.las", f"Failed LAS resolution: {las_p1}"
        print("[Pass] LAS path resolution OK.")

        # Test Photo resolution (t_0001 should have 2 photos)
        photos_t1 = dm.get_photos_for_row(dm.df.iloc[0].to_dict())
        assert len(photos_t1) == 2, f"Expected 2 photos for t_0001, got {len(photos_t1)}"
        print(f"[Pass] Photo resolution OK: {len(photos_t1)} photos found for t_0001.")

        # Test manual photos priority in get_photos_for_row (do not add extra files from b_key)
        cv2.imwrite(str(photos_t / "t_0001_extra.jpg"), img1)
        dm.photo_index['t_0001'].append(photos_t / "t_0001_extra.jpg")
        row_manual = {'FileName': 't_0001.las', 'photos': 'photos/t/t_0001.jpg'}
        res_m = dm.get_photos_for_row(row_manual)
        assert len(res_m) == 1 and res_m[0].name == "t_0001.jpg", f"Expected exactly 1 manual photo, got {res_m}"
        print("[Pass] get_photos_for_row manual column priority verified.")

        # Test Photo resolution for b_0001 (should be empty, project object without photo)
        photos_b1 = dm.get_photos_for_row(dm.df.iloc[2].to_dict())
        assert len(photos_b1) == 0, f"Expected 0 photos for b_0001, got {len(photos_b1)}"
        print("[Pass] Objects without photos handled cleanly (0 photos).")

        # 3. Test TreeTableModel editing & geometry retention
        df_geom = dm.df.copy()
        df_geom['geometry'] = ['POINT(1 2)', 'POINT(3 4)', 'POINT(5 6)']
        m_geom = TreeTableModel(df_geom)
        assert 'geometry' not in m_geom._columns
        ret_df = m_geom.get_dataframe()
        assert 'geometry' in ret_df.columns
        assert list(ret_df['geometry']) == ['POINT(1 2)', 'POINT(3 4)', 'POINT(5 6)']
        print("[Pass] TreeTableModel geometry preservation verified.")

        # Test sync_from_dataframe preserving geometry
        dm.df['geometry'] = ['POINT(1 2)', 'POINT(3 4)', 'POINT(5 6)']
        df_new = dm.df.copy().drop(columns=['geometry'])
        df_new.at[df_new.index[0], 'Species'] = 'Вяз'
        dm.sync_from_dataframe(df_new)
        assert dm.df.iloc[0]['Species'] == 'Вяз'
        assert 'geometry' in dm.df.columns
        assert dm.df.iloc[0]['geometry'] == 'POINT(1 2)'
        dm.df = dm.df.drop(columns=['geometry'])
        print("[Pass] ProjectDataManager.sync_from_dataframe geometry retention verified.")

        model = TreeTableModel(dm.df)
        assert model.rowCount() == 3
        
        # Edit Species of row 0 to "Дуб черешчатый"
        col_species = model._columns.index('Species')
        idx = model.index(0, col_species)
        success = model.setData(idx, "Дуб черешчатый")
        assert success
        assert model.is_dirty
        assert model.data(idx) == "Дуб черешчатый"
        print("[Pass] Model in-place editing OK: Species updated to 'Дуб черешчатый'.")

        # Edit Diam_cm of row 0 to 36.0
        col_diam = model._columns.index('Diam_cm')
        idx_diam = model.index(0, col_diam)
        model.setData(idx_diam, 36.0)
        assert float(model.data(idx_diam)) == 36.0
        print("[Pass] Model numeric editing OK: Diam_cm updated to 36.0.")

        # 4. Test Save Changes
        updated_df = model.get_dataframe()
        saved_ok, msg = dm.save_changes(updated_df)
        assert saved_ok, f"Save failed: {msg}"
        print(f"[Pass] Save changes OK: {msg}")

        # Check backup created
        assert (proj_dir / "Test_Scene_01_Tree_WGS.csv.bak").exists()
        assert (proj_dir / "Test_Scene_01_Tree_WGS.xlsx.bak").exists()
        print("[Pass] Automatic backups (.bak) created before save.")

        # Check re-loaded data matches edits
        dm2 = ProjectDataManager(proj_dir)
        row0 = dm2.df.iloc[0]
        assert row0['Species'] == "Дуб черешчатый"
        assert float(row0['Diam_cm']) == 36.0
        print("[Pass] Saved data verified from disk (Species='Дуб черешчатый', Diam_cm=36.0).")

        # Set up camera_meta.json to test its automatic update during renumbering
        cfg_dir = proj_dir / "photos" / "config"
        cfg_dir.mkdir(parents=True, exist_ok=True)
        import json
        with open(cfg_dir / "camera_meta.json", "w", encoding="utf-8") as f:
            json.dump({
                "photos/t/t_0002.jpg": {
                    "image_name": "t_0002.jpg",
                    "las_file": "t/t_0002.las",
                    "params": {"fx": 1000.0, "fy": 1000.0, "cx": 50.0, "cy": 50.0},
                    "T": np.eye(4).tolist()
                }
            }, f, indent=2)
        dm2._rebuild_indexes()

        # 5. TEST CONVERSION & RENUMBERING (Tree t_0002 -> Bush b_0002)
        print("\n--- Testing Reclassification and Renumbering ---")
        ok_conv, msg_conv = dm2.change_object_class(row_idx=1, target_class='b')
        assert ok_conv, f"Conversion failed: {msg_conv}"
        print(f"[Pass] change_object_class(row 1 -> 'b') succeeded: {msg_conv}")

        # Check that camera_meta.json was updated on disk with new keys/paths
        with open(cfg_dir / "camera_meta.json", "r", encoding="utf-8") as f:
            updated_meta = json.load(f)
        assert "photos/b/b_0002.jpg" in updated_meta, f"camera_meta not updated with new key! Keys: {updated_meta.keys()}"
        assert updated_meta["photos/b/b_0002.jpg"]["image_name"] == "b_0002.jpg"
        assert updated_meta["photos/b/b_0002.jpg"]["las_file"] == "b/b_0002.las"
        print("[Pass] camera_meta.json automatically updated with new class and paths on disk.")

        # Verify files on disk:
        # 1. Former t_0002.las should now be b_0002.las in b/
        assert (proj_dir / "b" / "b_0002.las").exists(), "Target b/b_0002.las does not exist!"
        assert not (proj_dir / "t" / "t_0002.las").exists(), "Old t/t_0002.las was not removed!"
        # 2. Former photo should now be in photos/b/b_0002.jpg
        assert (proj_dir / "photos" / "b" / "b_0002.jpg").exists(), "Target photos/b/b_0002.jpg does not exist!"
        assert not (proj_dir / "photos" / "t" / "t_0002.jpg").exists(), "Old photos/t/t_0002.jpg was not removed!"
        # 3. Existing files should remain intact
        assert (proj_dir / "t" / "t_0001.las").exists()
        assert (proj_dir / "b" / "b_0001.las").exists()
        print("[Pass] Physical files (.las and photos) moved and renumbered on disk correctly.")

        # 4. Check DataFrame attributes (rows sorted by class order and numeric index)
        row_b2 = dm2.df[dm2.df['FileName'] == 'b_0002.las'].iloc[0]
        row_b2_idx = dm2.df.index[dm2.df['FileName'] == 'b_0002.las'][0]
        assert row_b2['FileName'] == 'b_0002.las'
        assert row_b2['LifeForm'] == 'Кустарник'
        assert 'photos/b/b_0002.jpg' in row_b2['photos']
        print("[Pass] DataFrame updated with new FileName='b_0002.las', LifeForm='Кустарник', and photos path.")

        # 5. Convert it back: b_0002 -> t_0002
        ok_back, msg_back = dm2.change_object_class(row_idx=row_b2_idx, target_class='t')
        assert ok_back, f"Reverse conversion failed: {msg_back}"
        assert (proj_dir / "t" / "t_0002.las").exists()
        assert (proj_dir / "photos" / "t" / "t_0002.jpg").exists()
        row_t2 = dm2.df[dm2.df['FileName'] == 't_0002.las'].iloc[0]
        row_t2_idx = dm2.df.index[dm2.df['FileName'] == 't_0002.las'][0]
        assert row_t2['FileName'] == 't_0002.las'
        assert row_t2['LifeForm'] == 'Дерево'
        print("[Pass] Reverse conversion back to Tree (t) succeeded and renumbered without gaps.")

        # 5.1 TEST CONVERSION TO ANTHROPOGEN ('a')
        print("\n--- Testing Anthropogen (a) Class Reclassification ---")
        ok_a, msg_a = dm2.change_object_class(row_idx=row_t2_idx, target_class='a')
        assert ok_a, f"Conversion to 'a' failed: {msg_a}"
        assert (proj_dir / "a" / "a_0001.las").exists(), "Target a/a_0001.las does not exist!"
        assert (proj_dir / "photos" / "a" / "a_0001.jpg").exists(), "Target photos/a/a_0001.jpg does not exist!"
        row_a1 = dm2.df[dm2.df['FileName'] == 'a_0001.las'].iloc[0]
        row_a1_idx = dm2.df.index[dm2.df['FileName'] == 'a_0001.las'][0]
        assert row_a1['FileName'] == 'a_0001.las'
        assert row_a1['LifeForm'] == 'Антропоген'
        print("[Pass] Conversion to Anthropogen ('a') moved files and updated DataFrame correctly.")

        # Convert back: a_0001 -> t_0002
        ok_back2, msg_back2 = dm2.change_object_class(row_idx=row_a1_idx, target_class='t')
        assert ok_back2
        assert (proj_dir / "t" / "t_0002.las").exists()
        row_t2_final = dm2.df[dm2.df['FileName'] == 't_0002.las'].iloc[0]
        assert row_t2_final['FileName'] == 't_0002.las'
        assert row_t2_final['LifeForm'] == 'Дерево'
        print("[Pass] Reverse conversion from Anthropogen back to Tree succeeded.")

        # 6. Test GUI elements offscreen
        print("\n--- Testing GUI integration offscreen ---")
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
        from vision_app import VisionMainWindow
        win = VisionMainWindow()
        win.set_auto_save(False, save_settings=False)
        win.clear_custom_bindings(save=False)
        win.load_project(proj_dir)

        assert win.table_model is not None
        assert win.proxy_model.rowCount() == 3
        # Check column header name for LifeForm is 'Жизненная форма'
        col_lf = win.table_model._columns.index('LifeForm')
        header_text = win.table_model.headerData(col_lf, QtCore.Qt.Orientation.Horizontal)
        assert header_text == "Жизненная форма", f"Expected 'Жизненная форма', got '{header_text}'"
        print(f"[Pass] Column header for LifeForm is correctly '{header_text}'.")

        # Test selecting tree 0
        win.table_view.selectRow(0)
        assert win.insp_file.text() == "t_0001.las"
        assert win.insp_class.currentData() == 't'
        assert win.btn_toggle_class.text() in ["В кусты (b)", "🌿 В кусты (b)"]
        print("[Pass] Inspector panel synced cleanly: Class='t', Button='В кусты'.")

        # Test dock floating & docking
        assert win.dock_cloud is not None
        assert win.dock_photo is not None
        win.dock_cloud.setFloating(True)
        assert win.dock_cloud.isFloating(), "dock_cloud should be floating!"
        win.dock_photo.setFloating(True)
        assert win.dock_photo.isFloating(), "dock_photo should be floating!"
        win.reset_dock_layout()
        assert not win.dock_cloud.isFloating(), "dock_cloud should be docked!"
        assert not win.dock_photo.isFloating(), "dock_photo should be docked!"
        print("[Pass] Floating & Docking windows (QDockWidget) verified.")

        # Test point size configuration
        win.point_cloud_view.set_point_size(7)
        assert win.point_cloud_view.point_size == 7
        assert win.point_cloud_view.spin_point_size.value() == 7
        assert not hasattr(win.point_cloud_view, "slider_point_size")
        print("[Pass] Point size spinbox updated cleanly without duplicate slider.")

        # Test quick toggle class via UI action
        win.table_view.selectRow(1) # row 1: t_0002
        assert win.insp_file.text() == "t_0002.las"
        win.change_current_object_class('b')
        # Selection stays at row 1 (now b_0001.las), while moved object became b_0002.las at row 2
        assert win.table_view.selectionModel().selectedRows()[0].row() == 1
        assert win.insp_file.text() == "b_0001.las"
        moved_b2_rows = [
            win.table_model.get_row_dict(r)
            for r in range(win.table_model.rowCount())
            if win.table_model.get_row_dict(r).get('FileName') == 'b_0002.las'
        ]
        assert len(moved_b2_rows) == 1 and moved_b2_rows[0]['LifeForm'] == 'Кустарник'
        print("[Pass] UI change_current_object_class cleanly moved object to Bush (b_0002.las) without jumping to end.")

        # Select b_0002.las (row 2) and move to Anthropogen via UI
        win.table_view.selectRow(2)
        assert win.insp_file.text() == "b_0002.las"
        assert win.insp_class.currentData() == 'b'
        assert win.btn_toggle_class.text() in ["В деревья (t)", "🌳 В деревья (t)"]
        win.change_current_object_class('a')
        assert win.insp_file.text() == "a_0001.las"
        assert win.insp_class.currentData() == 'a'
        assert win.table_model.get_row_dict(win._current_row_idx)['LifeForm'] == "Антропоген"
        print("[Pass] UI change_current_object_class cleanly moved object to Anthropogen (a_0001.las).")

        # Test photo switcher on tree 0
        win.table_view.selectRow(0)
        assert len(win.photo_view.photos) == 2
        assert win.photo_view.current_index == 0
        win.photo_view.next_photo()
        assert win.photo_view.current_index == 1
        win.photo_view.prev_photo()
        assert win.photo_view.current_index == 0
        print("[Pass] Photo switcher (next/prev) functioning properly.")

        # Test selecting tree without photos (b_0001)
        b1_row = 0
        for r in range(win.proxy_model.rowCount()):
            src_r = win.proxy_model.mapToSource(win.proxy_model.index(r, 0)).row()
            if win.table_model.get_row_dict(src_r).get('FileName') == 'b_0001.las':
                b1_row = r
                break
        win.table_view.selectRow(b1_row)
        assert len(win.photo_view.photos) == 0
        assert win.photo_view.stack.currentWidget() == win.photo_view.placeholder
        print("[Pass] Project/object without photos displays placeholder card cleanly.")

        # Test Light / Dark Theme switching
        assert not hasattr(win, "btn_theme")
        assert hasattr(win, "act_toggle_theme") and win.act_toggle_theme is not None

        # Force dark mode first to start from known state
        win.set_theme(True, save_settings=False)
        assert win.is_dark_theme is True
        assert "Светлая тема" in win.act_toggle_theme.text()
        assert win.table_model.is_dark_theme is True
        assert win.point_cloud_view.is_dark_theme is True
        assert win.photo_view.is_dark_theme is True

        # Toggle to light mode
        win.toggle_theme()
        assert win.is_dark_theme is False
        assert "Тёмная тема" in win.act_toggle_theme.text()
        assert win.table_model.is_dark_theme is False
        assert win.point_cloud_view.is_dark_theme is False
        assert win.photo_view.is_dark_theme is False

        # Verify that background under photo and point cloud stays black (#131418) even in light theme
        assert win.photo_view.view.backgroundBrush().color().name().lower() == "#131418"
        assert "background-color: #131418" in win.photo_view.view.styleSheet()
        assert "background-color: #131418" in win.photo_view.placeholder.styleSheet()
        assert "background-color: #131418" in win.point_cloud_view.plotter.styleSheet()

        # Toggle back to dark mode
        win.toggle_theme()
        assert win.is_dark_theme is True
        assert "Светлая тема" in win.act_toggle_theme.text()
        assert win.table_model.is_dark_theme is True
        assert win.point_cloud_view.is_dark_theme is True
        assert win.photo_view.is_dark_theme is True
        print("[Pass] Light and Dark theme switching, menu states, and widget propagation verified.")

        # 7. Test ui_common, safe set_pixmap, load_las precision, 8/16-bit RGB, and ruler cleanup
        print("\n--- Testing ui_common and 3D/Photo fixes ---")
        from ui_common import HorizontalScrollArea as HSACommon, DARK_STYLESHEET, LIGHT_STYLESHEET
        hsa = HSACommon()
        hsa.set_dark_theme(True)
        assert "#16171d" in hsa.styleSheet()
        hsa.set_dark_theme(False)
        assert "#e9ecef" in hsa.styleSheet()
        print("[Pass] ui_common.HorizontalScrollArea theme switching verified.")

        # Safe set_pixmap with path string
        test_img_path = proj_dir / "test_fit.jpg"
        cv2.imwrite(str(test_img_path), np.full((120, 120, 3), 180, dtype=np.uint8))
        win.photo_view.view.set_pixmap(str(test_img_path))
        assert win.photo_view.view._pixmap_item is not None
        win.photo_view.view.fit_to_view()
        print("[Pass] PhotoGraphicsView.set_pixmap string/Path safe loading & fit_to_view verified.")

        # Test float64 coordinate precision, 8-bit and 16-bit RGB in load_las
        las_8bit_path = proj_dir / "test_8bit.las"
        header = laspy.LasHeader(point_format=3, version="1.2")
        header.offsets = [412345.0, 6123456.0, 150.0]
        header.scales = [0.001, 0.001, 0.001]
        las_data = laspy.LasData(header)
        las_data.x = np.array([412345.100, 412345.500], dtype=np.float64)
        las_data.y = np.array([6123456.100, 6123456.500], dtype=np.float64)
        las_data.z = np.array([150.0, 155.0], dtype=np.float64)
        las_data.red = np.array([200, 220], dtype=np.uint16)  # 8-bit <= 255
        las_data.green = np.array([100, 110], dtype=np.uint16)
        las_data.blue = np.array([50, 60], dtype=np.uint16)
        las_data.write(str(las_8bit_path))

        pc = win.point_cloud_view
        from vtkmodules.vtkRenderingCore import vtkBillboardTextActor3D
        pc.ruler_billboard = vtkBillboardTextActor3D()
        pc.load_las(las_8bit_path)
        assert pc.ruler_billboard is None, "ruler_billboard should be cleared in load_las"
        assert pc.raw_points is not None
        assert np.allclose(pc.raw_points[0], [-0.2, -0.2, 0.0], atol=1e-3)
        assert np.allclose(pc.raw_points[1], [0.2, 0.2, 5.0], atol=1e-3)
        assert pc.raw_rgb is not None
        assert pc.raw_rgb[0, 0] == 200 and pc.raw_rgb[0, 1] == 100 and pc.raw_rgb[0, 2] == 50
        print("[Pass] load_las float64 coordinate centering & 8-bit RGB verified.")

        # Test 16-bit RGB scaling
        las_16bit_path = proj_dir / "test_16bit.las"
        las_data2 = laspy.LasData(header)
        las_data2.x = np.array([412345.100, 412345.500], dtype=np.float64)
        las_data2.y = np.array([6123456.100, 6123456.500], dtype=np.float64)
        las_data2.z = np.array([150.0, 155.0], dtype=np.float64)
        las_data2.red = np.array([51200, 25600], dtype=np.uint16)
        las_data2.green = np.array([25600, 12800], dtype=np.uint16)
        las_data2.blue = np.array([12800, 6400], dtype=np.uint16)
        las_data2.write(str(las_16bit_path))
        pc.load_las(las_16bit_path)
        assert pc.raw_rgb[0, 0] == 200 and pc.raw_rgb[0, 1] == 100 and pc.raw_rgb[0, 2] == 50
        print("[Pass] load_las 16-bit RGB scaling verified.")

        # Test _fit_circle_2d with < 3 points
        assert pc._fit_circle_2d(np.empty((0, 2))) is None
        assert pc._fit_circle_2d(np.array([[1.0, 2.0]])) is None
        assert pc._fit_circle_2d(np.array([[1.0, 2.0], [3.0, 4.0]])) is None
        print("[Pass] _fit_circle_2d fast exit for n < 3 verified.")

        # Test _on_auto_fit_clicked automatic switch to horizontal from 'none' and 'vertical_xz'
        pc.combo_slice_mode.setCurrentIndex(pc.combo_slice_mode.findData("none"))
        assert pc.slice_mode == "none"
        pc._on_auto_fit_clicked()
        assert pc.slice_mode == "horizontal"
        assert pc.combo_slice_mode.currentData() == "horizontal"

        pc.combo_slice_mode.setCurrentIndex(pc.combo_slice_mode.findData("vertical_xz"))
        assert pc.slice_mode == "vertical_xz"
        pc._on_auto_fit_clicked()
        assert pc.slice_mode == "horizontal"
        assert pc.combo_slice_mode.currentData() == "horizontal"
        print("[Pass] _on_auto_fit_clicked automatically switches slice mode to horizontal verified.")

        # 8. Test preserving unsaved edits upon class change without manual save
        print("\n--- Testing Unsaved Edits Preservation on Class Change ---")
        win.table_view.selectRow(0)
        col_sp = win.table_model._columns.index('Species')
        col_diam = win.table_model._columns.index('Diam_cm')
        col_stem_def = win.table_model._columns.index('Stem_Defects')

        win.table_model.setData(win.table_model.index(0, col_sp), "Клён остролистный")
        win.table_model.setData(win.table_model.index(0, col_diam), 42.5)
        win.table_model.setData(win.table_model.index(0, col_stem_def), "Морозобоина")
        assert win.table_model.is_dirty

        # Call change_current_object_class('b') WITHOUT clicking save
        win.change_current_object_class('b')
        assert not win.table_model.is_dirty
        assert " *" not in win.windowTitle()
        assert win.table_view.selectionModel().selectedRows()[0].row() == 0

        # Verify moved row retained its edited values in memory and project manager
        moved_fn = win.project_manager.last_renumber_row_names.get(0)
        assert moved_fn
        moved_idx = next(
            r for r in range(win.table_model.rowCount())
            if win.table_model.get_row_dict(r).get('FileName') == moved_fn
        )
        curr_row_dict = win.table_model.get_row_dict(moved_idx)
        assert curr_row_dict['Species'] == "Клён остролистный"
        assert float(curr_row_dict['Diam_cm']) == 42.5
        assert curr_row_dict['Stem_Defects'] == "Морозобоина"

        # Re-load from disk to ensure renumber_all_objects actually saved these edits to CSV/XLSX
        dm_check = ProjectDataManager(proj_dir)
        row_disk = dm_check.df[dm_check.df['FileName'] == curr_row_dict['FileName']].iloc[0]
        assert row_disk['Species'] == "Клён остролистный"
        assert float(row_disk['Diam_cm']) == 42.5
        assert row_disk['Stem_Defects'] == "Морозобоина"
        print("[Pass] Unsaved edits safely synced and persisted on class change without data loss.")

        # 9. Test TreeFilterProxyModel with simultaneous class filter and special characters
        print("\n--- Testing TreeFilterProxyModel ---")
        win.combo_class_filter.setCurrentIndex(0)  # All
        win.search_edit.setText("")
        assert win.proxy_model.rowCount() == 3

        # Filter only bushes (class_filter_mode = 2)
        win.combo_class_filter.setCurrentIndex(2)  # Кустарники (b)
        b_count = win.proxy_model.rowCount()
        assert b_count > 0

        # Add search with regex special characters: e.g. "Клён (остролистный)"
        win.table_model.setData(win.table_model.index(0, col_sp), "Клён (остролистный)")
        win.search_edit.setText("Клён (остролистный)")
        assert win.proxy_model.rowCount() == 1
        assert win.proxy_model.data(win.proxy_model.index(0, col_sp)) == "Клён (остролистный)"

        # Unmatched opening parenthesis should not crash or raise error:
        win.search_edit.setText("Клён (")
        assert win.proxy_model.rowCount() == 1

        win.search_edit.setText("")
        win.combo_class_filter.setCurrentIndex(0)
        assert win.proxy_model.rowCount() == 3
        print("[Pass] TreeFilterProxyModel simultaneous filter and regex-safe text search verified.")

        # 10. Test separate editing of Crown_Defects and Stem_Defects in inspector
        print("\n--- Testing Crown_Defects and Stem_Defects separation in inspector ---")
        win.table_view.selectRow(0)
        win.insp_crown_defects.setText("Суховершинность")
        win.insp_stem_defects.setText("Дупло у комля")

        # Check data updated in table_model separately without comma concatenation
        row_data = win.table_model.get_row_dict(win._current_row_idx)
        assert row_data['Crown_Defects'] == "Суховершинность"
        assert row_data['Stem_Defects'] == "Дупло у комля"
        assert win.insp_crown_defects.text() == "Суховершинность"
        assert win.insp_stem_defects.text() == "Дупло у комля"
        assert win.insp_defects.text() == "Суховершинность"  # Alias check

        # Test typing with trailing space (feedback loop must NOT strip trailing space from widget)
        win.insp_crown_defects.setText("Сухие ")
        assert win.insp_crown_defects.text() == "Сухие ", "Trailing space in QLineEdit must be preserved while typing!"
        row_data_sp = win.table_model.get_row_dict(win._current_row_idx)
        assert row_data_sp['Crown_Defects'] == "Сухие", "Table model stores stripped value"
        print("[Pass] Crown_Defects and Stem_Defects separately edited and trailing spaces preserved without echo loop.")

        # 11. Test navigation shortcuts do not fire when text input has focus
        print("\n--- Testing shortcut focus isolation ---")
        win.show()
        QtWidgets.QApplication.processEvents()
        win.table_view.setFocus()
        QtWidgets.QApplication.processEvents()
        assert not win._is_text_input_focused()

        win.insp_crown_defects.setFocus()
        QtWidgets.QApplication.processEvents()
        assert win._is_text_input_focused()

        win.table_view.setFocus()
        QtWidgets.QApplication.processEvents()
        assert not win._is_text_input_focused()
        print("[Pass] _is_text_input_focused correctly detects focused input widgets.")

        # 12. Test bi-directional sync from table cell directly to inspector
        print("\n--- Testing Table-to-Inspector Bi-directional Sync ---")
        win.table_view.selectRow(0)
        curr_row = win._current_row_idx
        col_sp = win.table_model._columns.index('Species')
        col_diam = win.table_model._columns.index('Diam_cm')

        win.table_model.setData(win.table_model.index(curr_row, col_sp), "Липа мелколистная")
        assert win.insp_species.currentText() == "Липа мелколистная"

        win.table_model.setData(win.table_model.index(curr_row, col_diam), 55.0)
        assert abs(win.insp_diam.value() - 55.0) < 1e-3
        print("[Pass] Direct table_model.setData updates inspector fields automatically.")

        # 13. Test empty mask returns None when points out of frame
        meta_out_of_frame = {
            "params": {"fx": 1000.0, "fy": 1000.0, "cx": 50.0, "cy": 50.0},
            "T": [
                [1.0, 0.0, 0.0, -999999.0],
                [0.0, 1.0, 0.0, -999999.0],
                [0.0, 0.0, 1.0, 10.0],
                [0.0, 0.0, 0.0, 1.0]
            ],
            "las_file": "test_8bit.las"
        }
        test_photo_p = proj_dir / "test_fit.jpg"
        win.project_manager.camera_meta["photos/test_fit.jpg"] = meta_out_of_frame
        mask_res = win.project_manager.get_mask_pixmap_for_photo(test_photo_p, las_8bit_path)
        assert mask_res is None, "Mask should be None when all points are out of frame"
        print("[Pass] get_mask_pixmap_for_photo returns None when points out of frame.")

        print("\n--- Testing SpinBox Padding & Widths ---")
        from ui_common import DARK_STYLESHEET, LIGHT_STYLESHEET
        assert "padding-right: 22px;" in DARK_STYLESHEET
        assert "padding-right: 22px;" in LIGHT_STYLESHEET
        assert "QSpinBox::up-button" in DARK_STYLESHEET
        assert "QDoubleSpinBox::down-button" in LIGHT_STYLESHEET

        pc_view = win.point_cloud_view
        assert pc_view.spin_point_size.minimumWidth() >= 75
        assert pc_view.spin_slice_pos.minimumWidth() >= 85
        print("[Pass] SpinBox padding-right: 22px and minimum widths verified.")

        print("\n--- Testing 3D Eraser Functionality ---")
        eraser_test_las = proj_dir / "test_eraser_base.las"
        create_mock_tree_las(eraser_test_las, height=12.0)
        pc_view.load_las(eraser_test_las)
        app.processEvents()
        initial_count = len(pc_view.raw_points)
        assert initial_count > 0, "Point cloud should have points"
        assert pc_view.active_mask is not None and np.all(pc_view.active_mask)

        # 1. Test toggling eraser & ruler deactivation
        pc_view.btn_measure_ruler.setChecked(True)
        assert pc_view.ruler_active is True
        pc_view.btn_eraser.setChecked(True)
        assert pc_view.eraser_active is True
        assert pc_view.ruler_active is False, "Activating eraser should deactivate ruler"

        # 2. Test radius spinbox
        assert not hasattr(pc_view, "slider_eraser_radius")
        pc_view.spin_eraser_radius.setValue(0.35)
        assert abs(pc_view.eraser_radius - 0.35) < 1e-4
        pc_view.spin_eraser_radius.setValue(0.50)
        assert abs(pc_view.eraser_radius - 0.50) < 1e-4

        # 3. Test erase in full 3D cloud
        pc_view.combo_slice_mode.setCurrentIndex(0)
        pc_view.eraser_radius = 0.30
        coord = pv._vtk.vtkCoordinate()
        coord.SetCoordinateSystemToWorld()
        coord.SetValue(pc_view.raw_points[0][0], pc_view.raw_points[0][1], pc_view.raw_points[0][2])
        disp = coord.GetComputedDisplayValue(pc_view.plotter.renderer)

        pc_view._current_stroke_indices = []
        pc_view._erase_at_display_pos(disp[0], disp[1])
        erased_count = len(pc_view._current_stroke_indices)
        assert erased_count > 0, "Points should be erased under brush"
        assert len(pc_view.raw_points) == initial_count - erased_count
        assert pc_view.btn_eraser_undo.isEnabled()
        assert pc_view.btn_save_las.isEnabled()

        # 4. Test Undo
        pc_view.eraser_undo_stack.append(np.array(pc_view._current_stroke_indices, dtype=np.int64))
        pc_view.undo_eraser()
        assert len(pc_view.raw_points) == initial_count, "Undo should restore erased points"
        assert np.all(pc_view.active_mask)

        # 5. Test Reset
        pc_view._current_stroke_indices = []
        pc_view._erase_at_display_pos(disp[0], disp[1])
        assert len(pc_view.raw_points) < initial_count
        pc_view.reset_erased_points()
        assert len(pc_view.raw_points) == initial_count, "Reset should restore all points"

        # 6. Test Save Cleaned LAS with .bak backup
        pc_view._current_stroke_indices = []
        pc_view._erase_at_display_pos(disp[0], disp[1])
        cleaned_pts_count = len(pc_view.raw_points)
        test_save_las = proj_dir / "t_cleaned_test.las"
        shutil.copy2(eraser_test_las, test_save_las)
        save_res = pc_view.save_cleaned_las(test_save_las, show_dialog=False)
        assert save_res is True, "save_cleaned_las should succeed"
        assert test_save_las.with_suffix(".las.bak").exists(), "Backup .bak file should be created"
        saved_las = laspy.read(str(test_save_las))
        assert len(saved_las.x) == cleaned_pts_count, "Saved LAS should contain only cleaned points"
        print("[Pass] 3D Eraser erasing, radius sync, undo, reset, and .las save verified.")

        # 7. Test Auto-save on object switch (load_las)
        pc_view.load_las(test_save_las)
        app.processEvents()
        coord.SetValue(pc_view.raw_points[0][0], pc_view.raw_points[0][1], pc_view.raw_points[0][2])
        disp = coord.GetComputedDisplayValue(pc_view.plotter.renderer)
        pc_view._current_stroke_indices = []
        pc_view._erase_at_display_pos(disp[0], disp[1])
        assert pc_view.has_unsaved_changes() is True
        remaining_before_switch = len(pc_view.raw_points)

        # Switch to another cloud with eraser deactivated -> should auto-save test_save_las and load without TypeError
        pc_view.btn_eraser.setChecked(False)
        pc_view.load_las(las_8bit_path)
        assert "Ошибка чтения" not in pc_view.lbl_info.text(), f"load_las failed: {pc_view.lbl_info.text()}"
        assert pc_view.has_unsaved_changes() is False

        # Reload test_save_las from disk -> must contain the auto-saved cleaned points!
        reloaded = laspy.read(str(test_save_las))
        assert len(reloaded.x) == remaining_before_switch, "Eraser changes must be auto-saved on switch!"
        print("[Pass] Auto-save on object switch verified.")

        # 8. Test Dynamic UI visibility & Reset Docks action
        pc_view.btn_eraser.setChecked(False)
        assert pc_view.lbl_eraser_radius.isVisible() is False
        pc_view.btn_eraser.setChecked(True)
        assert pc_view.lbl_eraser_radius.isVisible() is True
        assert not hasattr(win, "btn_reset_docks")
        assert hasattr(win, "act_reset_layout") and win.act_reset_layout is not None
        win.act_reset_layout.trigger()
        print("[Pass] Dynamic eraser UI visibility and reset docks menu action verified.")

        # 9. Test All 9 classes in CLASS_CONFIG resolve their LifeForm names accurately
        print("\n--- Testing 9 Classes LifeForm Resolution ---")
        from attribute_model import get_lifeform_name_for_filename, CLASS_CONFIG
        expected_classes = ['t', 'b', 'a', 'g', 'f', 'm', 'h', 'v', 'p']
        for cls_code in expected_classes:
            assert cls_code in CLASS_CONFIG, f"Class {cls_code} missing in CLASS_CONFIG"
            expected_name = CLASS_CONFIG[cls_code]['name']
            sample_fn = f"{cls_code}_0001.las"
            resolved = get_lifeform_name_for_filename(sample_fn)
            assert resolved == expected_name, f"For {sample_fn}: expected '{expected_name}', got '{resolved}'"
            sample_path = f"photos/{cls_code}/001.jpg"
            resolved_p = get_lifeform_name_for_filename(sample_path)
            assert resolved_p == expected_name, f"For {sample_path}: expected '{expected_name}', got '{resolved_p}'"
        print("[Pass] All 9 classes correctly resolve their LifeForm names.")

        # 10. Test Bracket shortcuts [ and ]
        print("\n--- Testing Bracket Shortcuts [ and ] ---")
        pc_view.btn_eraser.setChecked(False)
        assert pc_view.eraser_active is False
        init_pt_size = pc_view.point_size
        ev_bracket_left = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_BracketLeft, QtCore.Qt.KeyboardModifier.NoModifier)
        pc_view.keyPressEvent(ev_bracket_left)
        assert pc_view.point_size == init_pt_size - 1, f"Expected {init_pt_size - 1}, got {pc_view.point_size}"
        ev_bracket_right = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_BracketRight, QtCore.Qt.KeyboardModifier.NoModifier)
        pc_view.keyPressEvent(ev_bracket_right)
        assert pc_view.point_size == init_pt_size, f"Expected {init_pt_size}, got {pc_view.point_size}"

        pc_view.btn_eraser.setChecked(True)
        assert pc_view.eraser_active is True
        pc_view.spin_eraser_radius.setValue(0.20)
        init_radius = pc_view.eraser_radius
        pc_view.keyPressEvent(ev_bracket_left)
        assert round(pc_view.eraser_radius, 2) == round(init_radius - 0.02, 2), f"Expected {init_radius - 0.02}, got {pc_view.eraser_radius}"
        pc_view.keyPressEvent(ev_bracket_right)
        assert round(pc_view.eraser_radius, 2) == round(init_radius, 2), f"Expected {init_radius}, got {pc_view.eraser_radius}"
        pc_view.btn_eraser.setChecked(False)
        print("[Pass] Bracket shortcuts [ and ] correctly adjust point_size (eraser OFF) and eraser_radius (eraser ON).")

        # 11. Test redo_eraser()
        print("\n--- Testing redo_eraser() ---")
        assert pc_view.raw_points is not None and len(pc_view.raw_points) > 0
        tot_pts = len(pc_view.raw_points)
        coord = pv._vtk.vtkCoordinate()
        coord.SetCoordinateSystemToWorld()
        coord.SetValue(pc_view.raw_points[0][0], pc_view.raw_points[0][1], pc_view.raw_points[0][2])
        disp = coord.GetComputedDisplayValue(pc_view.plotter.renderer)
        pc_view.btn_eraser.setChecked(True)
        pc_view._current_stroke_indices = []
        pc_view._erase_at_display_pos(disp[0], disp[1])
        erased_count = tot_pts - len(pc_view.raw_points)
        assert erased_count > 0, "Points should be erased"
        if pc_view._current_stroke_indices:
            pc_view.eraser_undo_stack.append(np.array(pc_view._current_stroke_indices, dtype=np.int64))
            pc_view.eraser_redo_stack.clear()
        assert len(pc_view.eraser_undo_stack) > 0

        # Undo
        pc_view.undo_eraser()
        assert len(pc_view.raw_points) == tot_pts, "Undo should restore erased points"
        assert len(pc_view.eraser_redo_stack) > 0, "Redo stack should have the undone stroke"

        # Redo
        pc_view.redo_eraser()
        assert len(pc_view.raw_points) == tot_pts - erased_count, "Redo should re-erase points"
        assert len(pc_view.eraser_redo_stack) == 0, "Redo stack should be empty after redo"
        pc_view.undo_eraser()
        pc_view.eraser_undo_stack.clear()
        pc_view.eraser_redo_stack.clear()
        pc_view.btn_eraser.setChecked(False)
        print("[Pass] redo_eraser() successfully re-applies erased stroke after undo_eraser().")

        # 12. Test cloud_saved triggering geometry recalculation and mask cache invalidation
        print("\n--- Testing cloud_saved Triggering Metric Recalculation & Mask Cache Invalidation ---")
        target_row = 0
        for r in range(win.table_model.rowCount()):
            rd = win.table_model.get_row_dict(r)
            if win.project_manager.get_photos_for_row(rd):
                target_row = r
                break

        row_dict = win.table_model.get_row_dict(target_row)
        las_p = win.project_manager.get_las_path_for_row(row_dict)
        assert las_p and las_p.exists(), f"LAS file {las_p} must exist"
        win.point_cloud_view.load_las(las_p)
        row_photos = win.project_manager.get_photos_for_row(row_dict)
        assert len(row_photos) > 0, "Selected row must have photos"
        test_photo = row_photos[0]

        win.project_manager._mask_cache[str(test_photo.resolve())] = QtGui.QPixmap(10, 10)
        assert str(test_photo.resolve()) in win.project_manager._mask_cache

        cloud_signal_received = []
        win.point_cloud_view.cloud_saved.connect(lambda p: cloud_signal_received.append(p))

        ok_save = win.point_cloud_view.save_cleaned_las(show_dialog=False)
        assert ok_save is True
        assert len(cloud_signal_received) >= 1, "cloud_saved signal was not emitted!"
        assert str(test_photo.resolve()) not in win.project_manager._mask_cache, "Mask cache should be invalidated!"
        print("[Pass] cloud_saved signal properly recalculates geometry metrics and invalidates mask cache.")

        # 13. Test detect_class_from_filename strict validation
        print("\n--- Testing Strict CLASS_CONFIG Validation in detect_class_from_filename ---")
        from attribute_model import detect_class_from_filename
        assert detect_class_from_filename("b/scan_0001.las") == 'b', "Should detect 'b' from parent directory"
        assert detect_class_from_filename("unknown_0001.las") == 't', "Unknown prefix should default to 't'"
        assert detect_class_from_filename("scan_0005.las") == 't', "Unrecognized prefix without folder should default to 't'"
        assert detect_class_from_filename("a/scan_0005.las") == 'a', "Should detect 'a' from parent folder"
        print("[Pass] detect_class_from_filename strictly validates classes and checks parent directories.")

        # 14. Test DBH slice position clamping on low shrub (height = 0.8 m)
        print("\n--- Testing Clamped DBH Slice Position on Low Shrub ---")
        shrub_las_path = proj_dir / "b" / "b_shrub_08.las"
        create_mock_tree_las(shrub_las_path, height=0.8, z_base=0.0)
        win.point_cloud_view.load_las(shrub_las_path)
        app.processEvents()
        idx_horiz = win.point_cloud_view.combo_slice_mode.findData("horizontal")
        win.point_cloud_view.combo_slice_mode.setCurrentIndex(idx_horiz)
        win.point_cloud_view._on_slice_dbh_clicked()
        assert win.point_cloud_view.slice_pos <= 0.8 + 1e-4, f"slice_pos {win.point_cloud_view.slice_pos} should be clamped to <= 0.8"
        assert win.point_cloud_view.current_slice_points is not None and len(win.point_cloud_view.current_slice_points) > 0, "current_slice_points should be non-empty after DBH clamping"
        print("[Pass] _on_slice_dbh_clicked() clamps slice_pos to <= 0.8 m and yields non-empty points on low shrub.")

        # 15. Test save_cleaned_las guard against saving 0 points
        print("\n--- Testing Guard Against Saving Empty Point Cloud ---")
        empty_test_las = proj_dir / "test_empty_guard.las"
        shutil.copy2(eraser_test_las, empty_test_las)
        orig_count = len(laspy.read(str(empty_test_las)).x)
        win.point_cloud_view.load_las(empty_test_las)
        app.processEvents()
        win.point_cloud_view.active_mask.fill(False)
        save_empty_res = win.point_cloud_view.save_cleaned_las(empty_test_las, show_dialog=False)
        assert save_empty_res is False, "save_cleaned_las should return False when all points are erased"
        reloaded_after_empty_attempt = laspy.read(str(empty_test_las))
        assert len(reloaded_after_empty_attempt.x) == orig_count, "File on disk must not be overwritten or corrupted"
        print("[Pass] save_cleaned_las() returns False and preserves disk file when active_mask is all False.")

        # 16. Test GPKG FileName alignment in _scan_and_load
        print("\n--- Testing GPKG Alignment by FileName in _scan_and_load ---")
        try:
            import geopandas as gpd
        except ImportError:
            gpd = None

        if gpd is not None:
            from shapely.geometry import Point
            gpkg_test_path = proj_dir / "Test_Scene_01_Tree_WGS.gpkg"
            curr_names = list(win.table_model.get_dataframe()['FileName'])
            assert len(curr_names) >= 2
            # Create a GeoDataFrame with reversed row order to strictly test lookup by FileName
            gdf_data = {
                'FileName': [curr_names[1], curr_names[0]],
                'geometry': [Point(30.0, 60.0), Point(10.0, 50.0)]
            }
            if len(curr_names) > 2:
                for idx, fn in enumerate(curr_names[2:], start=2):
                    gdf_data['FileName'].append(fn)
                    gdf_data['geometry'].append(Point(float(idx * 10), float(idx * 20)))

            gdf = gpd.GeoDataFrame(gdf_data, crs="EPSG:4326")
            gdf.to_file(gpkg_test_path, driver="GPKG")
            dm_gpkg = ProjectDataManager(proj_dir)
            assert 'geometry' in dm_gpkg.df.columns
            row_0 = dm_gpkg.df[dm_gpkg.df['FileName'] == curr_names[0]].iloc[0]
            assert row_0['geometry'] == Point(10.0, 50.0), f"Expected Point(10, 50), got {row_0['geometry']}"
            row_1 = dm_gpkg.df[dm_gpkg.df['FileName'] == curr_names[1]].iloc[0]
            assert row_1['geometry'] == Point(30.0, 60.0), f"Expected Point(30, 60), got {row_1['geometry']}"
        # 17. Test Modern Vector Icons and Toolbar Scrollability
        print("\n--- Testing Vector Icons and Toolbar Scrollability ---")
        from icons import SVG_PATHS, get_icon, get_pixmap
        for icon_key in SVG_PATHS:
            icon = get_icon(icon_key, size=24)
            assert not icon.isNull(), f"Icon '{icon_key}' must not be null!"
            # Test icon has pixmap
            pix = icon.pixmap(24, 24)
            assert not pix.isNull(), f"Pixmap for icon '{icon_key}' must not be null!"
        
        test_pm = get_pixmap("camera", size=48)
        assert not test_pm.isNull() and test_pm.width() == 48 and test_pm.height() == 48
        print(f"[Pass] All {len(SVG_PATHS)} vector SVG icons rendered cleanly into QIcon & QPixmap.")

        # Test scrollbars on point cloud viewer
        pcv = win.point_cloud_view
        assert pcv.scroll_top.horizontalScrollBarPolicy() == QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
        assert pcv.scroll_slice.horizontalScrollBarPolicy() == QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
        assert pcv.bar_top.layout().sizeConstraint() == QtWidgets.QLayout.SizeConstraint.SetMinimumSize
        assert pcv.bar_slice.layout().sizeConstraint() == QtWidgets.QLayout.SizeConstraint.SetMinimumSize

        # Simulate narrow window to ensure scrollbars activate
        orig_w = pcv.scroll_top.width()
        pcv.scroll_top.resize(300, pcv.scroll_top.height())
        QtWidgets.QApplication.processEvents()
        assert pcv.scroll_top.horizontalScrollBar().maximum() > 0, "Top toolbar scrollbar should be active when narrowed!"
        pcv.scroll_slice.resize(300, pcv.scroll_slice.height())
        QtWidgets.QApplication.processEvents()
        assert pcv.scroll_slice.horizontalScrollBar().maximum() > 0, "Slice toolbar scrollbar should be active when narrowed!"
        
        # Test scroll wheel interaction
        initial_val = pcv.scroll_top.horizontalScrollBar().value()
        wheel_ev = QtGui.QWheelEvent(
            QtCore.QPointF(50, 20),
            QtCore.QPointF(50, 20),
            QtCore.QPoint(0, 0),
            QtCore.QPoint(0, -120),
            QtCore.Qt.MouseButton.NoButton,
            QtCore.Qt.KeyboardModifier.NoModifier,
            QtCore.Qt.ScrollPhase.NoScrollPhase,
            False
        )
        pcv.scroll_top.wheelEvent(wheel_ev)
        assert pcv.scroll_top.horizontalScrollBar().value() > initial_val, "Wheel event should scroll toolbar horizontally!"

        # Test dragging scrollbar handle to the right moves value to the right
        sb_top = pcv.scroll_top.horizontalScrollBar()
        sb_top.setValue(0)
        ev_press = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseButtonPress, QtCore.QPointF(20, 3), QtCore.QPointF(20, 3), QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(sb_top, ev_press)
        ev_move = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseMove, QtCore.QPointF(120, 3), QtCore.QPointF(120, 3), QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(sb_top, ev_move)
        ev_release = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseButtonRelease, QtCore.QPointF(120, 3), QtCore.QPointF(120, 3), QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.NoButton, QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(sb_top, ev_release)
        assert sb_top.value() > 0, f"Dragging scrollbar handle right must increase value! Got: {sb_top.value()}"
        print("[Pass] Point cloud toolbars have active horizontal scrolling, wheel response, and native drag-right.")

        # Test theme toggle preserves icons
        win.toggle_theme()
        assert not win.is_dark_theme
        win.toggle_theme()
        assert win.is_dark_theme
        print("[Pass] Light/Dark theme toggles and icon refreshes verified.")

        # 18. Test Section 18: Eraser save state tracking, .bak renumbering, action_save_changes boolean return
        print("\n--- Testing Eraser Save State Tracking, .bak Renumbering & Save Status ---")
        # A. Eraser restore/undo state tracking
        test_restore_las = proj_dir / "t" / "test_restore.las"
        shutil.copy2(eraser_test_las, test_restore_las)
        pc_view = win.point_cloud_view
        pc_view.combo_slice_mode.setCurrentIndex(0)
        pc_view.btn_eraser.setChecked(True)
        pc_view.eraser_radius = 0.35
        pc_view.load_las(test_restore_las)

        orig_total = len(pc_view.raw_points) if pc_view.raw_points is not None else 0
        assert orig_total > 50, f"Should have full tree point cloud, got {orig_total}"
        assert pc_view.has_unsaved_changes() is False
        assert pc_view.btn_save_las.isEnabled() is False

        # Erase a few points around the cloud center
        mid_idx = len(pc_view.raw_points) // 2
        coord18 = pv._vtk.vtkCoordinate()
        coord18.SetCoordinateSystemToWorld()
        coord18.SetValue(pc_view.raw_points[mid_idx][0], pc_view.raw_points[mid_idx][1], pc_view.raw_points[mid_idx][2])
        disp = coord18.GetComputedDisplayValue(pc_view.plotter.renderer)
        pc_view._current_stroke_indices = []
        pc_view._erase_at_display_pos(disp[0], disp[1])
        pc_view.eraser_undo_stack.append(np.array(pc_view._current_stroke_indices, dtype=np.int64))
        assert pc_view.has_unsaved_changes() is True
        assert pc_view.btn_save_las.isEnabled() is True
        erased_total = len(pc_view.raw_points)
        assert 0 < erased_total < orig_total

        # Save cleaned cloud to disk
        save_ok = pc_view.save_cleaned_las(show_dialog=False)
        assert save_ok is True
        assert pc_view.has_unsaved_changes() is False
        assert pc_view.btn_save_las.isEnabled() is False

        # Now Undo the erase -> points are restored, cloud differs from saved state on disk!
        pc_view.undo_eraser()
        assert len(pc_view.raw_points) == orig_total
        assert pc_view.btn_save_las.isEnabled() is True, "btn_save_las must be re-enabled when restored points differ from saved cloud!"
        assert pc_view.has_unsaved_changes() is True, "has_unsaved_changes must be True after restoring points!"

        # Save again -> restored cloud saved back to disk
        save_restored_ok = pc_view.save_cleaned_las(show_dialog=False)
        assert save_restored_ok is True
        assert pc_view.has_unsaved_changes() is False
        assert pc_view.btn_save_las.isEnabled() is False
        disk_cloud = laspy.read(str(test_restore_las))
        assert len(disk_cloud.x) == orig_total, "Restored cloud points successfully written to disk!"

        # Now test Reset: Erase again, save, then Reset
        pc_view._current_stroke_indices = []
        pc_view._erase_at_display_pos(disp[0], disp[1])
        assert pc_view.has_unsaved_changes() is True
        pc_view.save_cleaned_las(show_dialog=False)
        assert pc_view.has_unsaved_changes() is False

        pc_view.reset_erased_points()
        assert len(pc_view.raw_points) == orig_total
        assert pc_view.btn_save_las.isEnabled() is True, "btn_save_las must be re-enabled after reset_erased_points() differs from saved cloud!"
        assert pc_view.has_unsaved_changes() is True
        print("[Pass] Eraser undo/reset after save_cleaned_las() properly tracks modifications and re-enables saving.")

        # B. Test renumber_all_objects with accompanying .bak files and deduplication
        ren_test_dir = test_dir / "ren_bak_test"
        ren_test_dir.mkdir(parents=True, exist_ok=True)
        t_folder = ren_test_dir / "t"
        t_folder.mkdir(parents=True, exist_ok=True)
        t1_las = t_folder / "t_0005.las"
        shutil.copy2(eraser_test_las, t1_las)
        t1_bak = t_folder / "t_0005.las.bak"
        shutil.copy2(eraser_test_las, t1_bak)

        df_ren = pd.DataFrame([{
            'FileName': 't_0005.las',
            'LifeForm': 'Дерево',
            'Species': 'Дуб',
            'Diam_cm': 40.0,
            'Height_m': 15.0,
            'Crown_Area_m2': 25.0,
            'Status': 'Хорошее',
            'Habitus': '',
            'Crown_Defects': '',
            'Stem_Defects': '',
            'Comment': '',
            'X': 100.0,
            'Y': 200.0,
            'Lat': 55.0,
            'Lon': 37.0,
            'photos': ''
        }])
        csv_ren = ren_test_dir / "Test_Scene_01_Tree_WGS.csv"
        df_ren.to_csv(csv_ren, index=False)

        dm_ren = ProjectDataManager(ren_test_dir)
        ren_ok, ren_msg = dm_ren.renumber_all_objects()
        assert ren_ok is True, f"renumber_all_objects failed: {ren_msg}"
        expected_new_las = t_folder / "t_0001.las"
        expected_new_bak = t_folder / "t_0001.las.bak"
        assert expected_new_las.exists(), "t_0001.las must exist after renumbering"
        assert expected_new_bak.exists(), "t_0001.las.bak must be moved alongside t_0001.las"
        assert not t1_bak.exists(), "Old t_0005.las.bak must no longer exist"
        print("[Pass] renumber_all_objects() successfully moved .las.bak alongside renumbered .las.")

        # C. Test action_save_changes() return value
        save_status = win.action_save_changes(show_dialog=False)
        assert isinstance(save_status, bool), "action_save_changes() must return a boolean status!"
        assert save_status is True, "action_save_changes() must return True on successful save!"
        print("[Pass] action_save_changes() returns boolean success status.")

        # 19. Test Section 19: Second-pass bug-fixes & stabilization
        print("\n--- Testing Second-Pass Bug Fixes & Stabilization ---")
        
        # A. btn_save_las.click() does not pass bool to custom_path
        test_sec19_las = proj_dir / "t" / "test_sec19.las"
        shutil.copy2(eraser_test_las, test_sec19_las)
        pc_view = win.point_cloud_view
        pc_view.load_las(test_sec19_las)
        mid_idx = len(pc_view.raw_points) // 2
        coord19 = pv._vtk.vtkCoordinate()
        coord19.SetCoordinateSystemToWorld()
        coord19.SetValue(pc_view.raw_points[mid_idx][0], pc_view.raw_points[mid_idx][1], pc_view.raw_points[mid_idx][2])
        disp = coord19.GetComputedDisplayValue(pc_view.plotter.renderer)
        pc_view._current_stroke_indices = []
        pc_view._erase_at_display_pos(disp[0], disp[1])
        assert pc_view.btn_save_las.isEnabled() is True
        # Clicking btn_save_las emits clicked(bool)
        pc_view.btn_save_las.click()
        assert pc_view.btn_save_las.isEnabled() is False, "btn_save_las must be disabled after saving via .click()!"
        assert pc_view.has_unsaved_changes() is False
        print("[Pass] btn_save_las.click() safely saves cloud without passing bool to custom_path.")

        # B. photo_view.set_photos resets current_las_path to None
        pv_test = win.photo_view
        sample_photos = [photos_t / "t_0001.jpg"] if (photos_t / "t_0001.jpg").exists() else []
        pv_test.current_las_path = test_sec19_las
        pv_test.set_photos(sample_photos, las_path=None)
        assert pv_test.current_las_path is None, "set_photos(photos, las_path=None) must clear current_las_path!"
        print("[Pass] photo_view.set_photos(photos, las_path=None) safely resets current_las_path.")

        # C. TreeTableModel.data(idx, EditRole) returns 'Хорошее' for empty Status and resolved lifeform for empty LifeForm
        test_df_row = pd.DataFrame([{
            'FileName': 'b_0999.las',
            'LifeForm': '',
            'Species': 'Калина',
            'Diam_cm': 12.0,
            'Height_m': 3.5,
            'Crown_Area_m2': 4.0,
            'Status': '',
            'Habitus': '',
            'Crown_Defects': '',
            'Stem_Defects': '',
            'Comment': '',
            'X': 10.0,
            'Y': 20.0,
            'Lat': 55.1,
            'Lon': 37.1,
            'photos': ''
        }])
        tm_test = TreeTableModel(test_df_row)
        col_status = tm_test._columns.index('Status')
        col_lf = tm_test._columns.index('LifeForm')
        idx_status = tm_test.index(0, col_status)
        idx_lf = tm_test.index(0, col_lf)
        
        status_edit = tm_test.data(idx_status, QtCore.Qt.ItemDataRole.EditRole)
        assert status_edit == "Хорошее", f"Expected 'Хорошее', got '{status_edit}'"
        lf_edit = tm_test.data(idx_lf, QtCore.Qt.ItemDataRole.EditRole)
        assert lf_edit == "Кустарник", f"Expected 'Кустарник', got '{lf_edit}'"
        
        # Test setData for Status emits dataChanged across all columns with the 4 roles
        roles_received = []
        def _on_data_changed(tl, br, roles):
            roles_received.append((tl.column(), br.column(), roles))
        tm_test.dataChanged.connect(_on_data_changed)
        tm_test.setData(idx_status, "Аварийное", QtCore.Qt.ItemDataRole.EditRole)
        assert len(roles_received) > 0
        last_change = roles_received[-1]
        assert last_change[0] == 0 and last_change[1] == len(tm_test._columns) - 1, "Status update must emit across full row"
        assert QtCore.Qt.ItemDataRole.BackgroundRole in last_change[2]
        print("[Pass] TreeTableModel.data(EditRole) fallbacks and full row repaint on Status change verified.")

        # D. recalculate_row_geometry_from_las preserves georeferenced X, Y (> 1000) when .las has local coords (< 100)
        df_geo = pd.DataFrame([{
            'FileName': 't_0001.las',
            'LifeForm': 'Дерево',
            'Species': 'Сосна',
            'Diam_cm': 30.0,
            'Height_m': 10.0,
            'Crown_Area_m2': 15.0,
            'Status': 'Хорошее',
            'Habitus': '',
            'Crown_Defects': '',
            'Stem_Defects': '',
            'Comment': '',
            'X': 554321.123,
            'Y': 6654321.456,
            'Lat': 55.75,
            'Lon': 37.61,
            'photos': ''
        }])
        geo_test_dir = test_dir / "geo_test"
        geo_test_dir.mkdir(parents=True, exist_ok=True)
        geo_t = geo_test_dir / "t"
        geo_t.mkdir(parents=True, exist_ok=True)
        geo_las = geo_t / "t_0001.las"
        create_mock_tree_las(geo_las, center_x=0.0, center_y=0.0, z_base=0.0, height=10.0)
        
        dm_geo = ProjectDataManager(geo_test_dir)
        dm_geo.df = df_geo.copy()
        dm_geo.las_index['t_0001.las'] = geo_las
        
        metrics = dm_geo.recalculate_row_geometry_from_las(0)
        assert metrics['X'] == 554321.123, f"Expected X to remain 554321.123, got {metrics['X']}"
        assert metrics['Y'] == 6654321.456, f"Expected Y to remain 6654321.456, got {metrics['Y']}"
        assert dm_geo.df.at[0, 'X'] == 554321.123
        assert dm_geo.df.at[0, 'Y'] == 6654321.456
        print("[Pass] recalculate_row_geometry_from_las preserves georeferenced X, Y coordinates.")

        # ==========================================
        # 20. TEST SECTION 20: THIRD-PASS EDGE CASES & HARDENING
        # ==========================================
        print("\n--- 20. Testing Third-Pass Edge Cases & Hardening ---")

        # A. TreeTableModel.setData rejects 'nan', 'inf', and negative values on Diam_cm
        test_df_num = pd.DataFrame([{
            'FileName': 't_0001.las',
            'LifeForm': 'Дерево',
            'Species': 'Береза',
            'Diam_cm': 20.0,
            'Height_m': 10.0,
            'Crown_Area_m2': 15.0,
            'Status': 'Хорошее',
            'Habitus': '',
            'Crown_Defects': '',
            'Stem_Defects': '',
            'Comment': '',
            'X': 0.0,
            'Y': 0.0,
            'Lat': 55.0,
            'Lon': 37.0,
            'photos': ''
        }])
        tm_num = TreeTableModel(test_df_num)
        col_diam = tm_num._columns.index('Diam_cm')
        idx_diam = tm_num.index(0, col_diam)

        assert not tm_num.setData(idx_diam, "nan", QtCore.Qt.ItemDataRole.EditRole), "setData must reject 'nan'"
        assert not tm_num.setData(idx_diam, "inf", QtCore.Qt.ItemDataRole.EditRole), "setData must reject 'inf'"
        assert not tm_num.setData(idx_diam, "-inf", QtCore.Qt.ItemDataRole.EditRole), "setData must reject '-inf'"
        assert not tm_num.setData(idx_diam, "-10.5", QtCore.Qt.ItemDataRole.EditRole), "setData must reject negative numbers"
        assert tm_num.data(idx_diam, QtCore.Qt.ItemDataRole.EditRole) == 20.0, "Diam_cm should remain unchanged after rejected edits"

        assert tm_num.setData(idx_diam, "42.5", QtCore.Qt.ItemDataRole.EditRole), "setData must accept valid non-negative float '42.5'"
        assert tm_num.data(idx_diam, QtCore.Qt.ItemDataRole.EditRole) == 42.5, "Diam_cm should be updated to 42.5"
        print("[Pass] TreeTableModel.setData numeric validation for NaN, inf, and negative values verified.")

        # B. Toggling btn_eraser.setChecked(False) while _is_erasing is True commits stroke to eraser_undo_stack
        sec20_dir = test_dir / "sec20_test"
        sec20_dir.mkdir(parents=True, exist_ok=True)
        sec20_las = sec20_dir / "t_0001.las"
        create_mock_tree_las(sec20_las)

        pcv_test = PointCloudViewer()
        pcv_test.load_las(sec20_las)
        initial_points_count = int(np.sum(pcv_test.active_mask))

        pcv_test.btn_eraser.setChecked(True)
        assert pcv_test.eraser_active is True

        # Simulate ongoing erase stroke
        pcv_test._is_erasing = True
        pcv_test._current_stroke_indices = [0, 1, 2, 3, 4]
        pcv_test.active_mask[[0, 1, 2, 3, 4]] = False

        # Toggle eraser off mid-stroke
        pcv_test.btn_eraser.setChecked(False)
        assert pcv_test.eraser_active is False
        assert pcv_test._is_erasing is False, "_is_erasing must be reset to False"
        assert len(pcv_test._current_stroke_indices) == 0, "_current_stroke_indices must be cleared"
        assert len(pcv_test.eraser_undo_stack) > 0, "Stroke must be committed to eraser_undo_stack"
        assert np.array_equal(pcv_test.eraser_undo_stack[-1], np.array([0, 1, 2, 3, 4], dtype=np.int64))

        # Call undo_eraser() to restore points
        pcv_test.undo_eraser()
        assert int(np.sum(pcv_test.active_mask)) == initial_points_count, "undo_eraser() must restore the erased points"
        print("[Pass] Toggling eraser off mid-stroke commits stroke to undo stack and restores points.")

        # C. renumber_all_objects() with mask in photos/mask/t/t_0005.png does not corrupt camera_meta.json
        proj_ren_dir = test_dir / "proj_ren"
        t_las_dir = proj_ren_dir / "t"
        photos_dir = proj_ren_dir / "photos" / "t"
        masks_dir = proj_ren_dir / "photos" / "mask" / "t"
        cfg_dir = proj_ren_dir / "photos" / "config"
        t_las_dir.mkdir(parents=True, exist_ok=True)
        photos_dir.mkdir(parents=True, exist_ok=True)
        masks_dir.mkdir(parents=True, exist_ok=True)
        cfg_dir.mkdir(parents=True, exist_ok=True)

        test_las_5 = t_las_dir / "t_0005.las"
        create_mock_tree_las(test_las_5)

        test_img_5 = photos_dir / "t_0005.jpg"
        test_img_5.write_bytes(b"fake_jpeg_data")

        test_mask_5 = masks_dir / "t_0005.png"
        test_mask_5.write_bytes(b"fake_mask_png_data")

        meta_content = {
            "photos/t/t_0005.jpg": {
                "image_name": "t_0005.jpg",
                "las_file": "t_0005.las",
                "focal": 50.0
            }
        }
        meta_path = cfg_dir / "camera_meta.json"
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta_content, f, indent=2)

        df_ren = pd.DataFrame([{
            'FileName': 't_0005.las',
            'LifeForm': 'Дерево',
            'Species': 'Липа',
            'Diam_cm': 25.0,
            'Height_m': 12.0,
            'Crown_Area_m2': 18.0,
            'Status': 'Хорошее',
            'Habitus': '',
            'Crown_Defects': '',
            'Stem_Defects': '',
            'Comment': '',
            'X': 0.0,
            'Y': 0.0,
            'Lat': 55.0,
            'Lon': 37.0,
            'photos': 'photos/t/t_0005.jpg'
        }])

        dm_ren = ProjectDataManager(proj_ren_dir)
        dm_ren.df = df_ren.copy()
        dm_ren.las_index['t_0005.las'] = test_las_5
        dm_ren.camera_meta = meta_content
        dm_ren.camera_meta_path = meta_path

        success, msg = dm_ren.renumber_all_objects()
        assert success, f"renumber failed: {msg}"
        assert "photos/t/t_0001.jpg" in dm_ren.camera_meta, f"Expected 'photos/t/t_0001.jpg' in camera_meta, got {list(dm_ren.camera_meta.keys())}"
        entry = dm_ren.camera_meta["photos/t/t_0001.jpg"]
        assert entry.get("image_name") == "t_0001.jpg", f"Expected image_name 't_0001.jpg', got {entry.get('image_name')}"
        assert entry.get("las_file") == "t_0001.las", f"Expected las_file 't_0001.las', got {entry.get('las_file')}"
        print("[Pass] renumber_all_objects() with mask in photos/mask/ does not corrupt camera_meta.json.")

        # D. discard_unsaved_changes() clears has_unsaved_changes() and suppresses auto-save in load_las()
        discard_las = test_dir / "test_discard.las"
        create_mock_tree_las(discard_las)

        pcv_discard = PointCloudViewer()
        pcv_discard.load_las(discard_las)
        assert not pcv_discard.has_unsaved_changes()

        pcv_discard._is_erasing = True
        pcv_discard.active_mask[:50] = False
        pcv_discard._current_stroke_indices = list(range(50))
        pcv_discard._finalize_active_eraser_stroke()
        assert pcv_discard.has_unsaved_changes(), "has_unsaved_changes() must be True after stroke"

        pcv_discard.discard_unsaved_changes()
        assert not pcv_discard.has_unsaved_changes(), "has_unsaved_changes() must be False after discard_unsaved_changes()"

        # Switch LAS (which auto-saves if has_unsaved_changes is True)
        pcv_discard.load_las(None)

        # Confirm file on disk still has all 300 points
        las_disk = laspy.read(discard_las)
        assert len(las_disk.points) == 300, f"Expected 300 points on disk, got {len(las_disk.points)}"
        print("[Pass] point_cloud_view.discard_unsaved_changes() suppresses auto-saving to disk.")

        # E. Verify proxy_model layoutChanged updates object counter
        if win.proxy_model:
            win.proxy_model.layoutChanged.emit()
            assert "Объект:" in win.lbl_tree_counter.text()
            print("[Pass] proxy_model layoutChanged signal updates object counter.")

        # 21. Test JSON-based Dropdown Choices and Custom Defect Entry
        print("\n--- 21. Testing JSON Dropdown Choices and Custom Defect Entry ---")
        from species_data import (
            DEFAULT_DROPDOWN_FILE,
            load_dropdown_choices,
            find_dropdown_choices_file,
            CROWN_DEFECTS_CHOICES,
            STEM_DEFECTS_CHOICES,
            HABITUS_CHOICES
        )
        from ui_common import EditableDropdown

        # A. Verify default dropdown_choices.json exists and contains required categories
        assert DEFAULT_DROPDOWN_FILE.exists(), f"Missing {DEFAULT_DROPDOWN_FILE}"
        choices = load_dropdown_choices()
        for cat in ["crown_defects", "stem_defects", "habitus", "status", "species", "life_forms"]:
            assert cat in choices, f"Category '{cat}' missing from loaded choices"
            assert isinstance(choices[cat], list) and len(choices[cat]) > 0

        assert "суховершинность" in [c.lower() for c in choices["crown_defects"]]
        assert "дупло" in [c.lower() for c in choices["stem_defects"]]
        assert "развилка" in [c.lower() for c in choices["habitus"]]
        print("[Pass] dropdown_choices.json structure and standard DB defect categories verified.")

        # B. Verify inspector fields are EditableDropdown and contain choices
        assert isinstance(win.insp_crown_defects, EditableDropdown)
        assert isinstance(win.insp_stem_defects, EditableDropdown)
        assert isinstance(win.insp_habitus, EditableDropdown)

        # C. Verify preset selection and custom defect entry
        win.table_view.selectRow(0)
        curr_row = win._current_row_idx
        
        # Test preset selection from dropdown
        win.insp_crown_defects.setCurrentText("дефолиация")
        win.insp_stem_defects.setCurrentText("морозобоина")
        win.insp_habitus.setCurrentText("наклонное аварийное (45 град. и более)")
        row_preset = win.table_model.get_row_dict(curr_row)
        assert row_preset['Crown_Defects'] == "дефолиация"
        assert row_preset['Stem_Defects'] == "морозобоина"
        assert row_preset['Habitus'] == "наклонное аварийное (45 град. и более)"

        # Test custom entry not present in presets
        custom_crown = "Кастомное поражение хвои 25%"
        custom_stem = "Специфический след трения о конструкцию"
        win.insp_crown_defects.setText(custom_crown)
        win.insp_stem_defects.setText(custom_stem)
        assert win.insp_crown_defects.text() == custom_crown
        assert win.insp_stem_defects.text() == custom_stem
        row_custom = win.table_model.get_row_dict(curr_row)
        assert row_custom['Crown_Defects'] == custom_crown
        assert row_custom['Stem_Defects'] == custom_stem
        print("[Pass] Preset selection and arbitrary custom defect text entry verified.")

        # D. Test dynamic reload of dropdowns from project-level or modified JSON
        custom_json = proj_dir / "dropdown_choices.json"
        with open(custom_json, "w", encoding="utf-8") as f:
            json.dump({
                "crown_defects": ["Тестовый дефект кроны A", "Тестовый дефект кроны B"],
                "stem_defects": ["Тестовый дефект ствола X"],
                "habitus": ["Тестовый габитус 1"]
            }, f, ensure_ascii=False, indent=2)

        win.reload_dropdown_choices(project_dir=proj_dir)
        crown_items = [win.insp_crown_defects.itemText(i) for i in range(win.insp_crown_defects.count())]
        stem_items = [win.insp_stem_defects.itemText(i) for i in range(win.insp_stem_defects.count())]
        assert "Тестовый дефект кроны A" in crown_items
        assert "Тестовый дефект ствола X" in stem_items

        # Clean up project-specific json and restore defaults
        custom_json.unlink()
        win.reload_dropdown_choices(project_dir=proj_dir)
        restored_crown = [win.insp_crown_defects.itemText(i) for i in range(win.insp_crown_defects.count())]
        assert "дефолиация" in restored_crown
        print("[Pass] Dynamic reload of dropdown choices from external JSON verified.")

        # =========================================================================
        # 22. Testing Architecture Refactoring, Undo/Redo/Bak, LRU Cache & Slice UI
        # =========================================================================
        print("\n--- 22. Testing Architecture Refactoring, Undo/Redo/Bak & LRU Cache ---")

        # A. Test btn_eraser_redo and its activation/deactivation during undo/redo
        pcv = win.point_cloud_view
        las_test_p = win.project_manager.get_las_path_for_row(win.table_model.get_row_dict(0))
        assert las_test_p is not None and las_test_p.exists(), f"LAS file for row 0 must exist: {las_test_p}"
        pcv.load_las(las_test_p)
        assert pcv.raw_points is not None and len(pcv.raw_points) > 0, "Points must be loaded in viewer"
        assert hasattr(pcv, "btn_eraser_redo"), "btn_eraser_redo must exist!"
        assert not pcv.btn_eraser_redo.isEnabled(), "Redo must be disabled initially!"
        assert not pcv.btn_eraser_undo.isEnabled(), "Undo must be disabled initially!"

        # Project a point to display coordinates to guarantee hitting the cloud
        coord_proj = pv._vtk.vtkCoordinate()
        coord_proj.SetCoordinateSystemToWorld()
        sample_pt = pcv.raw_points[0]
        coord_proj.SetValue(float(sample_pt[0]), float(sample_pt[1]), float(sample_pt[2]))
        disp_pt = coord_proj.GetComputedDisplayValue(pcv.plotter.renderer)

        # Perform an eraser stroke
        pcv.btn_eraser.setChecked(True)
        pcv._is_erasing = True
        pcv._erase_at_display_pos(disp_pt[0], disp_pt[1], render=False)
        pcv._finalize_active_eraser_stroke()

        assert len(pcv.eraser_undo_stack) > 0, "Eraser stroke must be in undo stack!"
        assert pcv.btn_eraser_undo.isEnabled()
        assert not pcv.btn_eraser_redo.isEnabled()

        # Undo the stroke
        pcv.undo_eraser()
        assert pcv.btn_eraser_redo.isEnabled(), "Redo button must be enabled after undo!"
        assert len(pcv.eraser_redo_stack) > 0

        # Redo the stroke
        pcv.redo_eraser()
        assert not pcv.btn_eraser_redo.isEnabled(), "Redo button must be disabled after redo!"
        assert pcv.btn_eraser_undo.isEnabled(), "Undo must be enabled after redo!"
        print("[Pass] btn_eraser_redo activation and state sync verified.")

        # Undo before B to return to clean saved baseline
        pcv.undo_eraser()
        assert not pcv.has_unsaved_changes()

        # B. Test cancel_unsaved_eraser_edits()
        orig_count = len(pcv.raw_points)
        sample_pt_b = pcv.raw_points[0]
        coord_proj.SetValue(float(sample_pt_b[0]), float(sample_pt_b[1]), float(sample_pt_b[2]))
        disp_pt_b = coord_proj.GetComputedDisplayValue(pcv.plotter.renderer)
        pcv._is_erasing = True
        pcv._erase_at_display_pos(disp_pt_b[0], disp_pt_b[1], render=False)
        pcv._finalize_active_eraser_stroke()
        assert len(pcv.raw_points) < orig_count
        assert pcv.has_unsaved_changes()

        pcv.cancel_unsaved_eraser_edits()
        assert not pcv.has_unsaved_changes(), "cancel_unsaved_eraser_edits must clear dirty state!"
        assert len(pcv.raw_points) == orig_count, "cancel_unsaved_eraser_edits must restore points!"
        assert not pcv.btn_save_las.isEnabled()
        print("[Pass] cancel_unsaved_eraser_edits successfully restored points on screen.")

        # C. Test restore_from_backup_las() after cloud is saved cropped to disk
        sample_pt_c = pcv.raw_points[0]
        coord_proj.SetValue(float(sample_pt_c[0]), float(sample_pt_c[1]), float(sample_pt_c[2]))
        disp_pt_c = coord_proj.GetComputedDisplayValue(pcv.plotter.renderer)
        pcv._is_erasing = True
        pcv._erase_at_display_pos(disp_pt_c[0], disp_pt_c[1], render=False)
        pcv._finalize_active_eraser_stroke()
        fewer_count = len(pcv.raw_points)
        assert fewer_count < orig_count
        saved_ok = pcv.save_cleaned_las(show_dialog=False)
        assert saved_ok, "save_cleaned_las must succeed"
        bak_file = las_test_p.with_suffix(las_test_p.suffix + ".bak")
        assert bak_file.exists(), ".las.bak must be created on disk"
        assert pcv.has_backup_las(), "has_backup_las() must return True"
        assert hasattr(pcv, "btn_eraser_restore_bak"), "btn_eraser_restore_bak must exist"
        assert pcv.btn_eraser_restore_bak.isEnabled(), "btn_eraser_restore_bak must be enabled when .bak exists"

        # Now restore from backup
        cloud_saved_signals = []
        pcv.cloud_saved.connect(lambda p: cloud_saved_signals.append(p))
        restore_ok = pcv.restore_from_backup_las(show_dialog=False)
        assert restore_ok, "restore_from_backup_las must return True"
        assert len(pcv.raw_points) == orig_count, f"Restored points {len(pcv.raw_points)} must match orig {orig_count}"
        assert len(cloud_saved_signals) > 0, "cloud_saved must be emitted upon restoration"
        print("[Pass] restore_from_backup_las restored original point count and emitted cloud_saved.")

        # D. Test slice UI dynamic visibility
        pcv.combo_slice_mode.setCurrentIndex(pcv.combo_slice_mode.findData("none"))
        QtWidgets.QApplication.processEvents()
        assert not pcv.slider_slice_pos.isVisible(), "slider_slice_pos must be hidden when slice_mode is 'none'"
        assert not pcv.spin_slice_pos.isVisible(), "spin_slice_pos must be hidden when slice_mode is 'none'"
        assert not pcv.btn_slice_dbh.isVisible(), "btn_slice_dbh must be hidden when slice_mode is 'none'"
        assert not pcv.combo_slice_thick.isVisible(), "combo_slice_thick must be hidden when slice_mode is 'none'"

        pcv.combo_slice_mode.setCurrentIndex(pcv.combo_slice_mode.findData("horizontal"))
        QtWidgets.QApplication.processEvents()
        assert pcv.slider_slice_pos.isVisible(), "slider_slice_pos must be visible when slice_mode is horizontal"
        assert pcv.spin_slice_pos.isVisible(), "spin_slice_pos must be visible when slice_mode is horizontal"
        assert pcv.btn_slice_dbh.isVisible(), "btn_slice_dbh must be visible when slice_mode is horizontal"
        assert pcv.combo_slice_thick.isVisible(), "combo_slice_thick must be visible when slice_mode is horizontal"
        pcv.combo_slice_mode.setCurrentIndex(pcv.combo_slice_mode.findData("none"))
        print("[Pass] Dynamic slice UI visibility (_update_slice_ui_visibility) verified.")

        # E. Test PhotoViewer LRU Cache
        pv_widget = win.photo_view
        photos_row0 = win.project_manager.get_photos_for_row(win.table_model.get_row_dict(0))
        photo_t1 = photos_row0[0] if photos_row0 else list(proj_dir.glob("photos/**/*.jpg"))[0]
        pv_widget.clear_photo_cache()
        assert pv_widget.get_photo_cache_size() == 0
        pix1 = pv_widget._load_pixmap_exif_safe(photo_t1)
        assert not pix1.isNull()
        assert pv_widget.get_photo_cache_size() == 1
        pix2 = pv_widget._load_pixmap_exif_safe(photo_t1)
        assert pix1 is pix2, "Consecutive load of same photo must return cached QPixmap instance!"
        print("[Pass] PhotoViewer LRU cache verified.")

        # F. Test table delegates and inspector recalc button
        assert hasattr(win, "btn_recalc_geom"), "btn_recalc_geom must exist!"
        win._current_row_idx = 0
        win.btn_recalc_geom.click()
        QtWidgets.QApplication.processEvents()
        curr_row_data = win.table_model.get_row_dict(0)
        assert float(curr_row_data['Height_m']) > 0.0
        assert float(curr_row_data['Crown_Area_m2']) > 0.0

        # Test EditableComboBoxDelegate present on table columns
        cols = win.table_model._columns
        if 'Species' in cols:
            del_sp = win.table_view.itemDelegateForColumn(cols.index('Species'))
            assert del_sp is not None, "EditableComboBoxDelegate must be assigned to Species column"
        if 'Status' in cols:
            del_st = win.table_view.itemDelegateForColumn(cols.index('Status'))
            assert del_st is not None, "EditableComboBoxDelegate must be assigned to Status column"
        print("[Pass] Inspector recalc button and table delegates verified.")

        # =========================================================================
        # 23. Testing Category Move Row Preservation & Bug Audit Fixes
        # =========================================================================
        print("\n--- 23. Testing Category Move Row Preservation & Bug Audit Fixes ---")

        # A. Primary bug: moving object to another category must keep table selection at current working position
        sec23_proj = test_dir / "Sec23_StayAtRow"
        sec23_proj.mkdir(parents=True, exist_ok=True)
        sec23_rows = []
        for idx_t in range(1, 7):
            fn_t = f"t_{idx_t:04d}.las"
            create_mock_tree_las(sec23_proj / "t" / fn_t, height=10.0 + idx_t)
            sec23_rows.append({
                'FileName': fn_t, 'LifeForm': 'Дерево', 'Species': f'Сосна_{idx_t}',
                'Diam_cm': 20.0 + idx_t, 'Height_m': 10.0 + idx_t, 'Crown_Area_m2': 12.0,
                'Status': 'Хорошее', 'photos': ''
            })
        for idx_b in range(1, 3):
            fn_b = f"b_{idx_b:04d}.las"
            create_mock_tree_las(sec23_proj / "b" / fn_b, height=2.5 + idx_b)
            sec23_rows.append({
                'FileName': fn_b, 'LifeForm': 'Кустарник', 'Species': f'Сирень_{idx_b}',
                'Diam_cm': 0.0, 'Height_m': 2.5 + idx_b, 'Crown_Area_m2': 4.0,
                'Status': 'Хорошее', 'photos': ''
            })
        pd.DataFrame(sec23_rows).to_csv(sec23_proj / "Sec23_StayAtRow_Tree_WGS.csv", index=False, encoding='utf-8-sig')

        # Pre-apply search/filter before opening new project to verify B as well
        win.search_edit.setText("Сосна_1")
        win.combo_class_filter.setCurrentIndex(1)
        win.load_project(sec23_proj)

        # B. Verify current_project_dir & filter reset on load_project
        assert win.current_project_dir == sec23_proj, f"current_project_dir must be updated, got {win.current_project_dir}"
        assert win.search_edit.text() == "", "search_edit must reset on load_project"
        assert win.combo_class_filter.currentIndex() == 0, "combo_class_filter must reset on load_project"
        assert win.proxy_model.rowCount() == 8

        # Select row 2 (t_0003.las / Сосна_3) and move to 'm' (Растительный массив -> goes to row 7)
        win.table_view.selectRow(2)
        assert win.insp_file.text() == "t_0003.las"
        win.change_current_object_class('m')
        sel_after = win.table_view.selectionModel().selectedRows()
        assert len(sel_after) == 1 and sel_after[0].row() == 2, (
            f"Expected selection to remain at row 2, got {sel_after[0].row() if sel_after else None}"
        )
        # Remaining trees shifted up: former t_0004 (Сосна_4) is now t_0003.las at row 2
        assert win.insp_file.text() == "t_0003.las"
        assert win.insp_species.currentText() == "Сосна_4"
        last_row_d = win.table_model.get_row_dict(7)
        assert last_row_d['FileName'] == "m_0001.las" and last_row_d['Species'] == "Сосна_3"

        # Enable filter "Деревья (t)" (index 1 -> 5 trees left), select visible row 2 (Сосна_4), move to 'm'
        win.combo_class_filter.setCurrentIndex(1)
        assert win.proxy_model.rowCount() == 5
        win.table_view.selectRow(2)
        assert win.insp_species.currentText() == "Сосна_4"
        win.change_current_object_class('m')
        assert win.proxy_model.rowCount() == 4
        sel_filt = win.table_view.selectionModel().selectedRows()
        assert len(sel_filt) == 1 and sel_filt[0].row() == 2, (
            f"Under filter, selection must stay at row 2 instead of jumping to 0, got {sel_filt[0].row() if sel_filt else None}"
        )
        assert win.insp_species.currentText() == "Сосна_5"

        # Move last visible row under filter (row 3: Сосна_6) -> must clamp cleanly to new last row (2)
        win.table_view.selectRow(3)
        win.change_current_object_class('m')
        assert win.proxy_model.rowCount() == 3
        sel_clamped = win.table_view.selectionModel().selectedRows()
        assert len(sel_clamped) == 1 and sel_clamped[0].row() == 2
        print("[Pass] Category move preserves current table row (full & filtered) and load_project resets filters.")

        # C. TreeTableModel.setData on extra float/int columns (pandas numeric safety)
        df_extra = pd.DataFrame([{
            'FileName': 't_0001.las', 'LifeForm': 'Дерево', 'Species': '',
            'Diam_cm': 20.0, 'Height_m': 10.0, 'Crown_Area_m2': 12.0,
            'Status': 'Хорошее', 'Habitus': '', 'Crown_Defects': '', 'Stem_Defects': '',
            'Comment': '', 'X': 0.0, 'Y': 0.0, 'Lat': 0.0, 'Lon': 0.0, 'photos': '',
            'D_izm': np.nan, 'TreeId': 1
        }])
        tm_extra = TreeTableModel(df_extra)
        col_d_izm = tm_extra._columns.index('D_izm')
        col_tid = tm_extra._columns.index('TreeId')
        assert tm_extra.setData(tm_extra.index(0, col_d_izm), "24,5")
        assert abs(float(tm_extra._df.at[0, 'D_izm']) - 24.5) < 1e-6
        assert tm_extra.setData(tm_extra.index(0, col_d_izm), "")
        assert pd.isna(tm_extra._df.at[0, 'D_izm'])
        assert not tm_extra.setData(tm_extra.index(0, col_d_izm), "not_a_number")
        assert tm_extra.setData(tm_extra.index(0, col_tid), "42")
        assert int(tm_extra._df.at[0, 'TreeId']) == 42
        assert not tm_extra.setData(tm_extra.index(0, col_tid), "12.5")
        print("[Pass] TreeTableModel.setData safely handles extra float and integer columns.")

        # D. _sync_inspector_from_row with NaN/None/invalid values
        win._sync_inspector_from_row({
            'FileName': 't_0001.las', 'Diam_cm': float('nan'), 'Height_m': None,
            'Crown_Area_m2': 'bad', 'Species': float('nan'), 'Status': float('nan'),
            'Comment': None
        })
        assert win.insp_diam.value() == 0.0
        assert win.insp_height.value() == 0.0
        assert win.insp_crown.value() == 0.0
        assert win.insp_species.currentText() == ""
        assert win.insp_status.currentText() == "Хорошее"
        assert win.insp_comment.toPlainText() == ""
        print("[Pass] Inspector safely handles NaN/None/malformed row values.")

        # E. restore_from_backup_las while has_unsaved_changes() is True must NOT overwrite .bak with unsaved edits
        bak_guard_las = sec23_proj / "t" / "t_0001.las"
        pcv.load_las(bak_guard_las)
        app.processEvents()
        orig_pts_23 = len(pcv.raw_points)
        c23 = pv._vtk.vtkCoordinate()
        c23.SetCoordinateSystemToWorld()
        c23.SetValue(float(pcv.raw_points[0][0]), float(pcv.raw_points[0][1]), float(pcv.raw_points[0][2]))
        d23 = c23.GetComputedDisplayValue(pcv.plotter.renderer)
        pcv._is_erasing = True
        pcv._erase_at_display_pos(d23[0], d23[1], render=False)
        pcv._finalize_active_eraser_stroke()
        assert len(pcv.raw_points) < orig_pts_23
        assert pcv.save_cleaned_las(show_dialog=False) is True
        # Now erase MORE points WITHOUT saving (has_unsaved_changes() == True), then restore from .bak
        c23.SetValue(float(pcv.raw_points[-1][0]), float(pcv.raw_points[-1][1]), float(pcv.raw_points[-1][2]))
        d23_2 = c23.GetComputedDisplayValue(pcv.plotter.renderer)
        pcv._is_erasing = True
        pcv._erase_at_display_pos(d23_2[0], d23_2[1], render=False)
        pcv._finalize_active_eraser_stroke()
        assert pcv.has_unsaved_changes() is True
        assert pcv.restore_from_backup_las(show_dialog=False) is True
        assert len(pcv.raw_points) == orig_pts_23, (
            f"restore_from_backup_las must restore all {orig_pts_23} points, got {len(pcv.raw_points)}"
        )
        print("[Pass] restore_from_backup_las preserves backup when dirty unsaved edits exist.")

        # F. _fill_missing_geometry_from_las only fills zero/missing metrics without overwriting existing Height_m/X/Y
        geom_preserve_dir = test_dir / "GeomPreserve"
        create_mock_tree_las(geom_preserve_dir / "t" / "t_0001.las", center_x=0.0, center_y=0.0, z_base=0.0, height=10.0)
        pd.DataFrame([{
            'FileName': 't_0001.las', 'LifeForm': 'Дерево', 'Species': 'Берёза',
            'Diam_cm': 20.0, 'Height_m': 25.0, 'Crown_Area_m2': 0.0,
            'Status': 'Хорошее', 'X': -50.0, 'Y': -40.0, 'Lat': 0.0, 'Lon': 0.0, 'photos': ''
        }]).to_csv(geom_preserve_dir / "GeomPreserve_Tree_WGS.csv", index=False, encoding='utf-8-sig')
        dm_gp = ProjectDataManager(geom_preserve_dir)
        assert float(dm_gp.df.at[0, 'Crown_Area_m2']) > 0.0, "Missing Crown_Area_m2 must be filled"
        assert float(dm_gp.df.at[0, 'Height_m']) == 25.0, "Existing Height_m=25.0 must NOT be overwritten"
        assert float(dm_gp.df.at[0, 'X']) == -50.0 and float(dm_gp.df.at[0, 'Y']) == -40.0, "Existing X/Y must NOT be overwritten"
        print("[Pass] _fill_missing_geometry_from_las fills only missing fields and preserves existing metrics.")

        # G. _rebuild_indexes works when parent directory name contains 'photos'
        parent_photos_proj = test_dir / "my_photos_archive" / "proj_x"
        create_mock_tree_las(parent_photos_proj / "t" / "t_0001.las", height=9.0)
        pd.DataFrame([{
            'FileName': 't_0001.las', 'LifeForm': 'Дерево', 'Height_m': 9.0, 'Crown_Area_m2': 5.0,
            'X': 1.0, 'Y': 2.0, 'Status': 'Хорошее', 'photos': ''
        }]).to_csv(parent_photos_proj / "proj_x_Tree_WGS.csv", index=False, encoding='utf-8-sig')
        dm_pp = ProjectDataManager(parent_photos_proj)
        assert 't_0001.las' in dm_pp.las_index, "LAS index must include t_0001.las even if parent path contains 'photos'"
        print("[Pass] _rebuild_indexes ignores 'photos' in ancestor directory names.")

        # H. reload_dataframe does not emit data_changed_signal
        reload_signals = []
        tm_extra.data_changed_signal.connect(lambda: reload_signals.append(True))
        tm_extra.reload_dataframe(df_extra)
        assert len(reload_signals) == 0, "reload_dataframe must not emit data_changed_signal"
        print("[Pass] TreeTableModel.reload_dataframe does not falsely emit data_changed_signal.")

        # I. Verify Ctrl+Y is not registered ambiguously across multiple QShortcuts
        ctrl_y_count = 0
        for sc in win.findChildren(QtGui.QShortcut):
            seqs = sc.keys() if hasattr(sc, "keys") and sc.keys() else [sc.key()]
            if any(k.toString() == "Ctrl+Y" for k in seqs):
                ctrl_y_count += 1
        assert ctrl_y_count == 1, f"Expected Ctrl+Y in exactly 1 QShortcut, found {ctrl_y_count}"
        print("[Pass] No ambiguous duplicate Ctrl+Y QShortcut.")

        # 24. Test new features: Species sorting, Prefix Autocomplete, Auto-Save, Keybindings & Help, Close Confirmation
        print("\n--- Testing Section 24: Species Sorting, Prefix Autocomplete, Auto-Save, Keybindings, Close Confirmation ---")
        from species_data import ru_alpha_sort_key, load_dropdown_choices
        from vision_app import (
            KeyBindingsDialog,
            normalize_key_sequence,
            is_key_sequence_reserved,
        )

        # A. Alphabetical species list & common taxation entries
        choices_loaded = load_dropdown_choices(project_dir=proj_dir)
        sp_list = choices_loaded["species"]
        assert sp_list == sorted(sp_list, key=ru_alpha_sort_key), "Species list must be sorted alphabetically (ru_alpha_sort_key)!"
        for expected_sp in [
            "Берёза",
            "Сосна",
            "Ель",
            "Дуб",
            "Липа",
            "Клён",
            "Вяз",
            "Лиственница",
            "Осина",
            "Тополь",
        ]:
            assert expected_sp in sp_list, f"Missing expected taxation species: {expected_sp}"
        assert win.insp_species.count() == len(sp_list) + 1, "Inspector species dropdown count mismatch"
        assert [win.insp_species.itemText(i) for i in range(1, win.insp_species.count())] == sp_list
        print(f"[Pass] Species list sorted alphabetically with {len(sp_list)} taxation entries.")

        # B. Prefix autocomplete (no substring false positives like 'в' -> 'Берёза', 'лист' -> 'Липа мелколистная')
        completer = win.insp_species.completer()
        assert completer is not None, "insp_species must have a completer"
        assert completer.filterMode() == QtCore.Qt.MatchFlag.MatchStartsWith, "Completer must use MatchStartsWith"

        def _get_completions(prefix: str):
            completer.setCompletionPrefix(prefix)
            out = []
            for i in range(completer.completionCount()):
                completer.setCurrentRow(i)
                out.append(completer.currentCompletion())
            return out

        comp_v = _get_completions("в")
        assert comp_v and all(c.lower().startswith("в") for c in comp_v), f"Unexpected matches for 'в': {comp_v}"
        assert all("берёза" not in c.lower() for c in comp_v), f"'в' must not suggest Берёза: {comp_v}"

        comp_list = _get_completions("лист")
        assert any(c.startswith("Лиственница") for c in comp_list), f"Expected Лиственница for 'лист', got {comp_list}"
        assert all("липа" not in c.lower() for c in comp_list), f"'лист' must not suggest Липа мелколистная: {comp_list}"

        comp_bere = _get_completions("бере")
        assert any(c == "Берёза" for c in comp_bere), f"Expected ё/е equivalence for 'бере', got {comp_bere}"
        comp_kle = _get_completions("кле")
        assert any(c == "Клён" for c in comp_kle), f"Expected ё/е equivalence for 'кле', got {comp_kle}"
        print("[Pass] Prefix autocomplete matches strictly by prefix with ё/е equivalence.")

        # C. Optional Auto-Save toggle + disk CSV persistence
        assert not win.chk_auto_save.isChecked()
        assert not win.act_auto_save.isChecked()
        win.set_auto_save(True, save_settings=False)
        assert win.chk_auto_save.isChecked() and win.act_auto_save.isChecked()

        win.table_view.selectRow(0)
        app.processEvents()
        orig_row0 = win.table_model.get_row_dict(0)
        orig_comment_row0 = str(orig_row0.get('Comment', '') or '')
        win.insp_comment.setPlainText("Автосохранение_тест_24")
        app.processEvents()
        win.flush_auto_save()
        assert not win.table_model.is_dirty, "Auto-save must clear is_dirty after flush"

        # Verify persisted on disk without clicking Save
        sec23_csv = sec23_proj / "Sec23_StayAtRow_Tree_WGS.csv"
        df_disk_check = pd.read_csv(sec23_csv, encoding="utf-8-sig")
        t1_disk = df_disk_check[df_disk_check['FileName'] == 't_0001.las'].iloc[0]
        assert t1_disk['Comment'] == "Автосохранение_тест_24", f"Auto-save did not write to CSV: {t1_disk['Comment']}"

        # Restore original comment with auto-save still on, then turn auto-save back off
        win.insp_comment.setPlainText(orig_comment_row0)
        app.processEvents()
        win.flush_auto_save()
        assert not win.table_model.is_dirty
        win.set_auto_save(False, save_settings=False)
        assert not win.chk_auto_save.isChecked()
        print("[Pass] Auto-save toggle persists edits automatically to disk and respects disable.")

        # D. Custom Keybinding conflict detection, execution, dialog, and built-in help
        assert normalize_key_sequence("ц") == "W", f"Russian 'ц' should normalize to 'W', got {normalize_key_sequence('ц')}"
        assert normalize_key_sequence("Ctrl+ы") == "Ctrl+S"

        for reserved_key in ["W", "S", "A", "D", "E", "[", "]", "F10", "Ctrl+S", "Ctrl+O", "Ctrl+Z", "Ctrl+Y", "Up", "Down", "ц", "ы", "ф", "в", "у", "х", "ъ"]:
            is_res, reason = is_key_sequence_reserved(reserved_key)
            assert is_res and reason, f"Reserved shortcut '{reserved_key}' must be blocked!"

        ok_block, _ = win.add_custom_binding("W", "Species", "Берёза", show_warning=False, save=False)
        assert not ok_block, "Reserved key 'W' must be rejected by add_custom_binding"

        ok_bind1, _ = win.add_custom_binding("1", "Species", "Берёза", show_warning=False, save=False)
        assert ok_bind1, "Free key '1' should bind cleanly"
        ok_dup, _ = win.add_custom_binding("1", "Species", "Сосна", show_warning=False, save=False)
        assert not ok_dup, "Duplicate key '1' must be rejected when bound to another attribute"
        ok_bind2, _ = win.add_custom_binding("2", "Status", "Аварийное", show_warning=False, save=False)
        assert ok_bind2, "Free key '2' should bind cleanly"

        win.table_view.selectRow(0)
        app.processEvents()
        applied1 = win._apply_custom_binding({"key": "1", "field": "Species", "value": "Берёза"})
        applied2 = win._apply_custom_binding({"key": "2", "field": "Status", "value": "Аварийное"})
        assert applied1 and applied2
        row0_after_bind = win.table_model.get_row_dict(0)
        assert row0_after_bind['Species'] == "Берёза", f"Expected Species='Берёза', got {row0_after_bind['Species']}"
        assert row0_after_bind['Status'] == "Аварийное", f"Expected Status='Аварийное', got {row0_after_bind['Status']}"
        assert win.table_model.is_dirty, "Applying custom binding with auto-save off must mark table_model dirty"

        dlg_bind = KeyBindingsDialog(win, win)
        assert dlg_bind.table.rowCount() == 2, f"Expected 2 rows in KeyBindingsDialog, got {dlg_bind.table.rowCount()}"
        dlg_bind.close()

        # Verify help dialogs build rich HTML without crashing (stub blocking QMessageBox.information)
        shown_help_msgs = []
        orig_msg_info = QtWidgets.QMessageBox.information
        QtWidgets.QMessageBox.information = staticmethod(lambda parent, title, text, *a, **kw: shown_help_msgs.append((title, text)) or QtWidgets.QMessageBox.StandardButton.Ok)
        try:
            win._show_bindings_help()
            win._show_shortcuts_help()
        finally:
            QtWidgets.QMessageBox.information = orig_msg_info
        assert len(shown_help_msgs) == 2
        assert "Берёза" in shown_help_msgs[0][1] and "Справка" in shown_help_msgs[0][0]
        assert "Берёза" in shown_help_msgs[1][1]

        win.clear_custom_bindings(save=False)
        assert len(win.custom_bindings) == 0
        print("[Pass] Custom keybinding validation, execution, dialog, and help verified.")

        # F. Inline prefix substitution in KeyBindingsDialog & inspector, top window placement, and 3D eraser rollback UX/shortcuts
        # F1. Top window placement (menuBar TopRightCorner) & freed main toolbar space
        top_corner = win.menuBar().cornerWidget(QtCore.Qt.Corner.TopRightCorner)
        assert top_corner is not None, "Auto-save & bindings bar must sit in menuBar TopRightCorner"
        assert win.chk_auto_save.parentWidget() is top_corner or top_corner.isAncestorOf(win.chk_auto_save)
        assert win.btn_bindings.parentWidget() is top_corner or top_corner.isAncestorOf(win.btn_bindings)
        win.resize(1280, 760)
        win.show()
        app.processEvents()
        assert top_corner.geometry().y() == 0 and top_corner.geometry().bottom() <= win.menuBar().height()
        tb_main = win.findChild(QtWidgets.QToolBar)
        assert tb_main is not None
        assert win.chk_auto_save.parentWidget() is not tb_main and win.btn_bindings.parentWidget() is not tb_main
        assert win.btn_renumber.isVisible(), "Moving auto-save and bindings to top bar must free toolbar space for Renumber"
        assert win.chk_auto_save.isVisible() and win.btn_bindings.isVisible()

        # F2. Windows-style prefix substitution, Up/Down/Enter navigation, and popup-safe Backspace deletion
        def _send_dropdown_key(cb_widget, key, text="", mods=QtCore.Qt.KeyboardModifier.NoModifier):
            popup_w = cb_widget.completer().popup() if cb_widget.completer() else None
            target = popup_w if (popup_w is not None and popup_w.isVisible()) else cb_widget.lineEdit()
            QtWidgets.QApplication.sendEvent(target, QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, key, mods, text))
            app.processEvents()

        dlg_inline = KeyBindingsDialog(win, win)
        dlg_inline.show()
        app.processEvents()
        cb_val = dlg_inline.value_dropdown
        le_val = cb_val.lineEdit()
        le_val.clear()
        le_val.setFocus()
        app.processEvents()

        # Navigate popup Up/Down and commit with Enter inside KeyBindingsDialog
        for ch in "бер":
            _send_dropdown_key(cb_val, QtCore.Qt.Key.Key_A, ch)
        assert le_val.text() == "Берёза", f"Expected inline substitution 'Берёза', got {le_val.text()!r}"
        assert le_val.selectedText() == "ёза", f"Expected selected suffix 'ёза', got {le_val.selectedText()!r}"
        assert cb_val.completer().popup().isVisible(), "Suggestion popup must be visible after typing 'бер'"
        assert cb_val.canonical_text() == "Берёза"

        _send_dropdown_key(cb_val, QtCore.Qt.Key.Key_Down)
        assert le_val.text() == "Берёза карельская"
        _send_dropdown_key(cb_val, QtCore.Qt.Key.Key_Down)
        assert le_val.text() == "Берёза плосколистная"
        _send_dropdown_key(cb_val, QtCore.Qt.Key.Key_Up)
        assert le_val.text() == "Берёза карельская"
        _send_dropdown_key(cb_val, QtCore.Qt.Key.Key_Return)
        assert dlg_inline.isVisible(), "Enter inside KeyBindingsDialog value_dropdown must not close the dialog"
        assert le_val.text() == "Берёза карельская" and le_val.selectedText() == ""
        assert not cb_val.completer().popup().isVisible()

        # Also verify Backspace works while popup is open in KeyBindingsDialog
        le_val.clear()
        for ch in "бер":
            _send_dropdown_key(cb_val, QtCore.Qt.Key.Key_A, ch)
        assert cb_val.completer().popup().isVisible()
        for exp_dlg_bs in ["Бе", "Б", ""]:
            _send_dropdown_key(cb_val, QtCore.Qt.Key.Key_Backspace)
            assert le_val.text() == exp_dlg_bs, f"KeyBindingsDialog Backspace via popup expected {exp_dlg_bs!r}, got {le_val.text()!r}"
        assert not cb_val.completer().popup().isVisible()

        le_val.setText("береза")
        assert cb_val.canonical_text() == "Берёза"
        dlg_inline.close()

        # Verify Windows-style typing, Up/Down/Enter, and Backspace through open popup in inspector species field
        win.table_view.selectRow(0)
        app.processEvents()
        cb_insp = win.insp_species
        le_insp = cb_insp.lineEdit()
        le_insp.clear()
        le_insp.setFocus()
        app.processEvents()

        # Case 1: Type "бер" -> Down x3 ("Берёза повислая") -> Up x1 ("Берёза плосколистная") -> Enter commits without changing table row
        for ch in "бер":
            _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_A, ch)
        assert cb_insp.completer().popup().isVisible()
        _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Down)
        assert le_insp.text() == "Берёза карельская"
        _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Down)
        assert le_insp.text() == "Берёза плосколистная"
        _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Down)
        assert le_insp.text() == "Берёза повислая"
        _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Up)
        assert le_insp.text() == "Берёза плосколистная"
        _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Return)
        assert not cb_insp.completer().popup().isVisible()
        assert le_insp.text() == "Берёза плосколистная"
        assert win.table_model.get_row_dict(0)["Species"] == "Берёза плосколистная"
        assert win.table_view.selectionModel().selectedRows()[0].row() == 0

        # Case 2: Typing "бер" with popup OPEN, then 3 Backspaces dispatched to popup yield "Бе" -> "Б" -> ""
        le_insp.clear()
        for ch in "бер":
            _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_A, ch)
        assert le_insp.text() == "Берёза" and le_insp.selectedText() == "ёза"
        assert cb_insp.completer().popup().isVisible()
        assert win.table_model.get_row_dict(0)["Species"] == "Берёза"

        for exp_txt in ["Бе", "Б", ""]:
            _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Backspace)
            assert le_insp.text() == exp_txt, f"Expected {exp_txt!r} after popup Backspace, got {le_insp.text()!r}"
        assert not cb_insp.completer().popup().isVisible()
        assert win.table_model.get_row_dict(0)["Species"] == ""

        # Case 3: Typo fix mid-word while popup is OPEN: "ба" -> Backspace -> "Б" -> "ер" -> "Берёза"
        for ch in "ба":
            _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_A, ch)
        assert le_insp.text() == "Барбарис" and cb_insp.completer().popup().isVisible()
        _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Backspace)
        assert le_insp.text() == "Б", f"Expected 'Б' after popup typo Backspace, got {le_insp.text()!r}"
        for ch in "ер":
            _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_A, ch)
        assert le_insp.text() == "Берёза" and le_insp.selectedText() == "ёза"

        # Case 4: Existing "Берёза повислая" erases char-by-char via Backspace even when popup opens for prefixes
        cb_insp.setCurrentText("Берёза повислая")
        le_insp.setCursorPosition(len(le_insp.text()))
        app.processEvents()
        target_str = "Берёза повислая"
        for cut in range(len(target_str) - 1, -1, -1):
            _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Backspace)
            exp_slice = target_str[:cut]
            assert le_insp.text() == exp_slice, f"Char-by-char Backspace via popup expected {exp_slice!r}, got {le_insp.text()!r}"

        # Case 5: Ctrl+A + Backspace while popup is open clears species field to ""
        for ch in "сос":
            _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_A, ch)
        assert le_insp.text() == "Сосна" and cb_insp.completer().popup().isVisible()
        _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_A, mods=QtCore.Qt.KeyboardModifier.ControlModifier)
        _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Backspace)
        assert le_insp.text() == "" and win.table_model.get_row_dict(0)["Species"] == ""

        # Case 6: Pressing Enter after species entry returns focus to table_view so arrows & W/S/A/D (and Russian Ц/Ы/Ф/В) work right away
        from PyQt6 import QtTest
        win.table_view.selectRow(0)
        app.processEvents()
        le_insp.setFocus()
        le_insp.clear()
        app.processEvents()
        assert win._is_text_input_focused(), "Species field should initially have text focus"
        for ch in "бер":
            _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_A, ch)
        _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Down)
        _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Return)
        assert not win._is_text_input_focused(), "Enter in insp_species must return focus to navigation (table_view)"
        assert app.focusWidget() is win.table_view

        # Immediately navigate next/prev object via S/W, Up/Down arrows, and Russian Ы/Ц
        QtTest.QTest.keyClick(win.table_view, QtCore.Qt.Key.Key_S)
        app.processEvents()
        assert win.table_view.selectionModel().selectedRows()[0].row() == 1, "S key after Enter must switch to next object"
        QtTest.QTest.keyClick(win.table_view, QtCore.Qt.Key.Key_W)
        app.processEvents()
        assert win.table_view.selectionModel().selectedRows()[0].row() == 0, "W key after Enter must switch to previous object"
        QtTest.QTest.keyClick(win.table_view, QtCore.Qt.Key.Key_Down)
        app.processEvents()
        assert win.table_view.selectionModel().selectedRows()[0].row() == 1, "Down arrow after Enter must switch to next object"
        QtTest.QTest.keyClick(win.table_view, QtCore.Qt.Key.Key_Up)
        app.processEvents()
        assert win.table_view.selectionModel().selectedRows()[0].row() == 0, "Up arrow after Enter must switch to previous object"

        QtWidgets.QApplication.sendEvent(win.table_view, QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, 0x042B, QtCore.Qt.KeyboardModifier.NoModifier, "ы"))
        app.processEvents()
        assert win.table_view.selectionModel().selectedRows()[0].row() == 1, "Russian Ы after Enter must switch to next object"
        QtWidgets.QApplication.sendEvent(win.table_view, QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, 0x0426, QtCore.Qt.KeyboardModifier.NoModifier, "ц"))
        app.processEvents()
        assert win.table_view.selectionModel().selectedRows()[0].row() == 0, "Russian Ц after Enter must switch to previous object"

        # Custom species text (when popup is closed) + Enter also returns focus to table_view
        le_insp.setFocus()
        le_insp.setText("Редкий вид")
        app.processEvents()
        _send_dropdown_key(cb_insp, QtCore.Qt.Key.Key_Return)
        assert not win._is_text_input_focused(), "Enter on custom text without popup must also return focus to table_view"

        # F3. Visible 3D eraser rollback toolbar + Ctrl+Z / Ctrl+Я & Ctrl+Y / Ctrl+Н directly on 3D plotter
        win.table_view.selectRow(0)
        app.processEvents()
        pcv_rb = win.point_cloud_view
        assert hasattr(pcv_rb, "bar_eraser") and hasattr(pcv_rb, "scroll_eraser")
        orig_pts_rb = len(pcv_rb.raw_points)
        pcv_rb.btn_eraser.setChecked(True)
        app.processEvents()
        assert pcv_rb.scroll_eraser.isVisible() and pcv_rb.btn_eraser_undo.isVisible()
        assert pcv_rb.btn_eraser_undo.geometry().right() < max(700, pcv_rb.width()), "Undo button must fit inside 3D viewer width"
        assert pcv_rb.btn_eraser_redo.geometry().right() < max(700, pcv_rb.width()), "Redo button must fit inside 3D viewer width"

        c_rb = pv._vtk.vtkCoordinate()
        c_rb.SetCoordinateSystemToWorld()
        c_rb.SetValue(float(pcv_rb.raw_points[0][0]), float(pcv_rb.raw_points[0][1]), float(pcv_rb.raw_points[0][2]))
        d_rb = c_rb.GetComputedDisplayValue(pcv_rb.plotter.renderer)
        pcv_rb._is_erasing = True
        pcv_rb._erase_at_display_pos(d_rb[0], d_rb[1], render=False)
        pcv_rb._finalize_active_eraser_stroke()
        erased_pts_rb = len(pcv_rb.raw_points)
        assert erased_pts_rb < orig_pts_rb and len(pcv_rb.eraser_undo_stack) == 1

        # Send Russian Ctrl+Я directly to plotter -> must undo without crashing VTK
        pcv_rb.plotter.setFocus()
        app.processEvents()
        QtWidgets.QApplication.sendEvent(
            pcv_rb.plotter,
            QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, 0x042F, QtCore.Qt.KeyboardModifier.ControlModifier, "я"),
        )
        app.processEvents()
        assert len(pcv_rb.raw_points) == orig_pts_rb, "Ctrl+Я on 3D plotter must undo eraser stroke"

        # Send Russian Ctrl+Н directly to plotter -> must redo without crashing VTK
        QtWidgets.QApplication.sendEvent(
            pcv_rb.plotter,
            QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, 0x041D, QtCore.Qt.KeyboardModifier.ControlModifier, "н"),
        )
        app.processEvents()
        assert len(pcv_rb.raw_points) == erased_pts_rb, "Ctrl+Н on 3D plotter must redo eraser stroke"

        # Undo cleanly via English Ctrl+Z and leave eraser off
        QtWidgets.QApplication.sendEvent(
            pcv_rb.plotter,
            QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_Z, QtCore.Qt.KeyboardModifier.ControlModifier, "z"),
        )
        app.processEvents()
        assert len(pcv_rb.raw_points) == orig_pts_rb
        pcv_rb.cancel_unsaved_eraser_edits()
        pcv_rb.btn_eraser.setChecked(False)
        # Re-apply row0 Species/Status from 24.D before 24.E closeEvent checks
        win.table_model.update_row_dict(0, {"Species": "Берёза", "Status": "Аварийное"})
        assert win.table_model.is_dirty
        print("[Pass] Binding inline substitution, top header placement, and 3D eraser rollback UX/shortcuts verified.")

        # G. Full Russian GUI localization (no anglicisms like Биндинг/Пресет/DBH/px) & Detailed UserGuideDialog
        from vision_app import UserGuideDialog
        assert "Назначение клавиш" in win.btn_bindings.text() and "Биндинг" not in win.btn_bindings.text()
        assert "назначения клавиш" in win.act_bindings.text().lower() and "биндинг" not in win.act_bindings.text().lower()
        assert "Справка" in win.btn_user_guide.text() and win.btn_user_guide.isVisible()
        dlg_ru = KeyBindingsDialog(win, win)
        assert "Назначение клавиш" in dlg_ru.windowTitle() and "Биндинг" not in dlg_ru.windowTitle()
        assert "Заранее заданные настройки" in dlg_ru.btn_presets.text() and "Пресет" not in dlg_ru.btn_presets.text()
        assert "Добавить назначение" in dlg_ru.btn_add.text()
        dlg_ru.close()

        assert "DBH" not in pcv_rb.btn_slice_dbh.text()
        assert "пикс." in pcv_rb.spin_point_size.suffix()
        assert pcv_rb.btn_eraser_restore_bak.text() == "Вернуть исходное"
        assert pcv_rb.btn_save_las.text() == "Сохранить облако"
        assert win.photo_view.btn_fit.text() in ("Наложить маску", "Маска: ВКЛ")

        guide_dlg = UserGuideDialog(win, is_dark=True)
        assert guide_dlg.toc_list.count() == 16
        html_doc = guide_dlg.browser.toHtml()
        assert "Назначение клавиш" in html_doc and "Заранее заданные настройки" in html_doc
        assert "Биндинг" not in html_doc and "пресет" not in html_doc.lower()
        guide_dlg.show_section("sec6")
        assert guide_dlg.toc_list.currentRow() == 5
        guide_dlg.search_edit.setText("ластик")
        guide_dlg._find_next()
        assert "из" in guide_dlg.lbl_search_status.text()
        guide_dlg._find_prev()
        assert guide_dlg.lbl_search_status.text()
        guide_dlg.search_edit.setText("несуществующееслово12345")
        guide_dlg._find_next()
        assert guide_dlg.lbl_search_status.text() == "Не найдено"
        guide_dlg.close()

        guide_light = UserGuideDialog(win, is_dark=False)
        guide_light.close()
        print("[Pass] Russian GUI localization (no anglicisms) and UserGuideDialog verified.")

        # E. Close confirmation ("X") behavior: Cancel / Save / Discard
        orig_plotter_close = win.point_cloud_view.plotter.close
        win.point_cloud_view.plotter.close = lambda: None
        try:
            # Dirty table from binding test above -> Cancel must ignore close and keep dirty
            win._prompt_unsaved_changes = lambda title, text: QtWidgets.QMessageBox.StandardButton.Cancel
            ev_cancel = QtGui.QCloseEvent()
            win.closeEvent(ev_cancel)
            assert not ev_cancel.isAccepted(), "Cancel must reject closeEvent"
            assert win.has_unsaved_project_changes(), "Cancel must preserve unsaved changes"

            # Save must accept close, clear dirty, and save edits to CSV
            win._prompt_unsaved_changes = lambda title, text: QtWidgets.QMessageBox.StandardButton.Save
            ev_save = QtGui.QCloseEvent()
            win.closeEvent(ev_save)
            assert ev_save.isAccepted(), "Save must accept closeEvent"
            assert not win.has_unsaved_project_changes(), "Save on close must clear unsaved changes"
            df_saved_close = pd.read_csv(sec23_csv, encoding="utf-8-sig")
            t1_saved = df_saved_close[df_saved_close['FileName'] == 't_0001.las'].iloc[0]
            assert t1_saved['Species'] == "Берёза" and t1_saved['Status'] == "Аварийное"

            # Unsaved 3D eraser change -> Discard must accept close and revert without saving .las
            win.table_view.selectRow(0)
            app.processEvents()
            pcv_close = win.point_cloud_view
            orig_pts_before_discard = len(pcv_close.raw_points)
            coord_close = pv._vtk.vtkCoordinate()
            coord_close.SetCoordinateSystemToWorld()
            coord_close.SetValue(
                float(pcv_close.raw_points[0][0]),
                float(pcv_close.raw_points[0][1]),
                float(pcv_close.raw_points[0][2]),
            )
            disp_close = coord_close.GetComputedDisplayValue(pcv_close.plotter.renderer)
            pcv_close._is_erasing = True
            pcv_close._erase_at_display_pos(disp_close[0], disp_close[1], render=False)
            pcv_close._finalize_active_eraser_stroke()
            assert len(pcv_close.raw_points) < orig_pts_before_discard
            assert win.has_unsaved_project_changes(), "Unsaved 3D cloud edit must trigger has_unsaved_project_changes()"

            win._prompt_unsaved_changes = lambda title, text: QtWidgets.QMessageBox.StandardButton.Discard
            win.table_model.update_row_dict(0, {'Comment': 'НЕ_СОХРАНЯТЬ_НА_ДИСК'})
            assert win.table_model.is_dirty
            ev_discard = QtGui.QCloseEvent()
            win.closeEvent(ev_discard)
            assert ev_discard.isAccepted(), "Discard must accept closeEvent"
            assert not win.has_unsaved_project_changes(), "Discard must clear unsaved state"
            assert not win.table_model.is_dirty, "Discard must clear table dirty state"
            df_after_discard = pd.read_csv(sec23_csv, encoding="utf-8-sig")
            t1_after_discard = df_after_discard[df_after_discard['FileName'] == 't_0001.las'].iloc[0]
            assert str(t1_after_discard.get('Comment', '') or '') != 'НЕ_СОХРАНЯТЬ_НА_ДИСК', "Discard must NOT write unsaved table edits to CSV"
            las_after_discard = laspy.read(sec23_proj / "t" / "t_0001.las")
            assert len(las_after_discard.x) == orig_pts_before_discard, "Discard must NOT modify .las file on disk"
            print("[Pass] Close confirmation ('Cancel', 'Save', 'Discard') works correctly for table and 3D cloud.")
        finally:
            win.point_cloud_view.plotter.close = orig_plotter_close

        # --- Section 25: Production Version, Frozen Paths, Auto-Updater & GUI Launcher ---
        print("\n--- Testing Section 25: Version 2.5.2, Auto-Updater & Launcher ---")
        import time
        import zipfile
        import version as ver_mod
        import updater as upd_mod

        assert ver_mod.APP_VERSION == "2.5.2"
        assert ver_mod.GITHUB_OWNER == "AlexandrErmilin"
        assert ver_mod.GITHUB_REPO == "Vision"
        assert ver_mod.APP_VERSION in win.windowTitle()
        assert hasattr(win, "act_check_updates") and "обновлен" in win.act_check_updates.text().lower()
        assert hasattr(win, "act_auto_check_updates") and win.act_auto_check_updates.isCheckable()

        assert upd_mod.is_newer_version("2.3.2", "2.3.1") is True
        assert upd_mod.is_newer_version("v2.10.0", "2.3.1") is True
        assert upd_mod.is_newer_version("2.3.1", "2.3.1") is False
        assert upd_mod.is_newer_version("2.3.0", "2.3.1") is False
        assert upd_mod.is_newer_version("not-a-ver", "2.3.1") is False

        sums = upd_mod.parse_sha256sums(
            "a" * 64 + "  Vision_Setup_2.3.2.exe\n" +
            "b" * 64 + " *Vision_2.3.2_win64.zip\n"
        )
        assert sums["Vision_Setup_2.3.2.exe"] == "a" * 64
        assert sums["Vision_2.3.2_win64.zip"] == "b" * 64

        mock_assets = [
            {"name": "Vision_Setup_2.3.2.exe", "browser_download_url": "https://example.com/setup.exe", "size": 200000000},
            {"name": "Vision_2.3.2_win64.zip", "browser_download_url": "https://example.com/portable.zip", "size": 190000000},
            {"name": "SHA256SUMS.txt", "browser_download_url": "https://example.com/SHA256SUMS.txt", "size": 256},
        ]
        mock_payload = {
            "tag_name": "v2.3.2",
            "name": "Vision v2.3.2",
            "body": "Исправлены ошибки и ускорена работа.",
            "html_url": "https://github.com/AlexandrErmilin/Vision/releases/tag/v2.3.2",
            "draft": False,
            "prerelease": False,
            "assets": mock_assets,
        }
        rel_inst = upd_mod.parse_github_release(mock_payload, prefer_installer=True)
        rel_zip = upd_mod.parse_github_release(mock_payload, prefer_installer=False)
        assert rel_inst is not None and rel_inst.asset_name == "Vision_Setup_2.3.2.exe" and rel_inst.is_installer is True
        assert rel_zip is not None and rel_zip.asset_name == "Vision_2.3.2_win64.zip" and rel_zip.is_installer is False
        assert rel_inst.checksums_url == "https://example.com/SHA256SUMS.txt"

        # Verify fallback when only one asset type is present
        rel_fallback = upd_mod.parse_github_release(
            {**mock_payload, "assets": [mock_assets[1]]}, prefer_installer=True
        )
        assert rel_fallback is not None and rel_fallback.asset_name == "Vision_2.3.2_win64.zip"

        # Verify UpdateDialog UI (Dark & Light) without anglicisms
        upd_dlg_dark = upd_mod.UpdateDialog(rel_inst, parent=win, is_dark=True)
        assert upd_dlg_dark.btn_update.text() == "Обновить сейчас"
        assert upd_dlg_dark.btn_skip.text() == "Пропустить эту версию"
        assert "Апдейт" not in upd_dlg_dark.windowTitle() and "Релиз" not in upd_dlg_dark.windowTitle()
        upd_dlg_dark.close()

        upd_dlg_light = upd_mod.UpdateDialog(rel_zip, parent=win, is_dark=False)
        upd_dlg_light.close()

        # Real end-to-end portable ZIP update execution via detached hidden PowerShell + robocopy
        e2e_root = test_dir / "e2e_portable_update"
        mock_app = e2e_root / "Vision"
        (mock_app / "_internal").mkdir(parents=True, exist_ok=True)
        (mock_app / "Vision.exe").write_text("OLD_2.3.1", encoding="utf-8")
        (mock_app / "_internal" / "old.dll").write_text("old", encoding="utf-8")
        (mock_app / "dropdown_choices.json").write_text("USER_CUSTOM", encoding="utf-8")

        mock_zip = e2e_root / "Vision_2.3.2_win64.zip"
        with zipfile.ZipFile(mock_zip, "w") as zf:
            zf.writestr("Vision/Vision.exe", "NEW_2.3.2")
            zf.writestr("Vision/_internal/new.dll", "new")
            zf.writestr("Vision/dropdown_choices.json", "DEFAULT")

        launched_ok = upd_mod.launch_portable_zip_update(
            mock_zip,
            app_dir=mock_app,
            exe_path=mock_app / "Vision.exe",
            current_pid=999999,
            relaunch=False,
        )
        assert launched_ok is True, "launch_portable_zip_update should launch updater script"

        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            if (
                (mock_app / "Vision.exe").exists()
                and (mock_app / "Vision.exe").read_text(encoding="utf-8") == "NEW_2.3.2"
                and not mock_zip.exists()
            ):
                break
            time.sleep(0.25)

        assert (mock_app / "Vision.exe").read_text(encoding="utf-8") == "NEW_2.3.2", "Vision.exe was not replaced by portable updater!"
        assert (mock_app / "_internal" / "new.dll").exists(), "New _internal/new.dll must exist after update"
        assert not (mock_app / "_internal" / "old.dll").exists(), "Stale _internal/old.dll must be removed by mirror"
        assert (mock_app / "dropdown_choices.json").read_text(encoding="utf-8") == "USER_CUSTOM", "User dropdown_choices.json must be preserved!"
        assert not mock_zip.exists(), "Downloaded update ZIP must be cleaned up after success"

        print("[Pass] Version, auto-updater parsing, SHA-256sums, UpdateDialog, and real portable ZIP update verified.")

        # --- Section 26: Critical Bug Fixes Verification ---
        print("\n--- Testing Section 26: Critical Bug Fixes (v2.3.4) ---")

        # 26.A: Repeated manual check_for_updates after finished UpdateCheckWorker deleteLater
        orig_worker_run = upd_mod.UpdateCheckWorker.run
        try:
            upd_mod.UpdateCheckWorker.run = lambda self_w: self_w.up_to_date.emit(ver_mod.APP_VERSION)
            orig_info = QtWidgets.QMessageBox.information
            try:
                QtWidgets.QMessageBox.information = lambda *a, **kw: QtWidgets.QMessageBox.StandardButton.Ok
                win.check_for_updates(manual=False)
                for _ in range(30):
                    app.processEvents()
                    if win._update_worker is None:
                        break
                    time.sleep(0.02)
                assert win._update_worker is None, "_clear_update_worker must reset _update_worker on finished"
                # Also simulate stale deleted worker reference before calling check_for_updates again
                stale_w = upd_mod.UpdateCheckWorker(manual=False, parent=win)
                stale_w.deleteLater()
                win._update_worker = stale_w
                app.processEvents()
                win.check_for_updates(manual=True)
                for _ in range(30):
                    app.processEvents()
                    if win._update_worker is None:
                        break
                    time.sleep(0.02)
            finally:
                QtWidgets.QMessageBox.information = orig_info
        finally:
            upd_mod.UpdateCheckWorker.run = orig_worker_run
        print("[Pass] 26.A Repeated check_for_updates safely handles finished/deleted UpdateCheckWorker.")

        # 26.B: pandas 3.1.0 strict int64 / StringDtype handling in setData, update_row_dict & CSV load
        df_strict = pd.DataFrame({
            "FileName": ["t_0001.las", "t_0002.las"],
            "LifeForm": ["Дерево", "Дерево"],
            "Species": ["Берёза", "Сосна"],
            "Diam_cm": pd.Series([10, 20], dtype="int64"),
            "Height_m": pd.Series(["5,5", "6,0"]),
            "Crown_Area_m2": pd.Series([4, 8], dtype="int64"),
            "Status": ["Хорошее", "Хорошее"],
            "ExtraInt": pd.Series([1, 2], dtype="int64"),
        })
        m_strict = TreeTableModel(df_strict)
        col_diam_s = m_strict._columns.index("Diam_cm")
        col_h_s = m_strict._columns.index("Height_m")
        assert m_strict.setData(m_strict.index(0, col_diam_s), 12.5) is True
        assert abs(float(m_strict._df.at[m_strict._df.index[0], "Diam_cm"]) - 12.5) < 1e-6
        m_strict.update_row_dict(0, {"Diam_cm": 14.75, "Height_m": 7.25, "Crown_Area_m2": 9.5})
        assert abs(float(m_strict._df.at[m_strict._df.index[0], "Diam_cm"]) - 14.75) < 1e-6
        assert abs(float(m_strict._df.at[m_strict._df.index[0], "Height_m"]) - 7.25) < 1e-6
        assert abs(float(m_strict._df.at[m_strict._df.index[0], "Crown_Area_m2"]) - 9.5) < 1e-6

        sec26_csv_dir = test_dir / "sec26_strict_csv"
        create_mock_tree_las(sec26_csv_dir / "t" / "t_0001.las")
        pd.DataFrame([{
            "FileName": "t_0001.las",
            "LifeForm": "Дерево",
            "Species": "Берёза",
            "Diam_cm": 15,
            "Height_m": "5,5",
            "Crown_Area_m2": 6,
            "Status": "Хорошее",
            "X": 100,
            "Y": 200,
        }]).to_csv(sec26_csv_dir / "sec26_Tree_WGS.csv", index=False, encoding="utf-8-sig")
        dm_strict = ProjectDataManager(sec26_csv_dir)
        assert pd.api.types.is_float_dtype(dm_strict.df["Diam_cm"].dtype)
        assert abs(float(dm_strict.df.iloc[0]["Height_m"]) - 5.5) < 1e-6
        print("[Pass] 26.B pandas 3.1 int64/comma-decimal edits and loads work cleanly without TypeError.")

        # 26.C: Safe portable ZIP update preserves user folders/files and handles brackets in path
        safe_root = test_dir / "e2e_safe [portable]"
        safe_app = safe_root / "Vision [2.3.1]"
        (safe_app / "_internal").mkdir(parents=True, exist_ok=True)
        (safe_app / "Project").mkdir(parents=True, exist_ok=True)
        (safe_app / "Vision.exe").write_text("OLD_EXE", encoding="utf-8")
        (safe_app / "_internal" / "old_lib.dll").write_text("old", encoding="utf-8")
        (safe_app / "dropdown_choices.json").write_text("USER_CUSTOM", encoding="utf-8")
        (safe_app / "Project" / "tree.las").write_text("USER_LAS_DATA", encoding="utf-8")
        (safe_app / "my_notes.txt").write_text("KEEP_ME", encoding="utf-8")

        safe_zip = safe_root / "Vision_2.3.4_win64.zip"
        with zipfile.ZipFile(safe_zip, "w") as zf:
            zf.writestr("Vision/Vision.exe", "NEW_EXE")
            zf.writestr("Vision/_internal/new_lib.dll", "new")
            zf.writestr("Vision/dropdown_choices.json", "DEFAULT")

        assert upd_mod.launch_portable_zip_update(
            safe_zip, app_dir=safe_app, exe_path=safe_app / "Vision.exe", current_pid=999999, relaunch=False
        ) is True
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            if (safe_app / "Vision.exe").read_text(encoding="utf-8") == "NEW_EXE" and not safe_zip.exists():
                break
            time.sleep(0.25)
        assert (safe_app / "Vision.exe").read_text(encoding="utf-8") == "NEW_EXE"
        assert (safe_app / "_internal" / "new_lib.dll").exists()
        assert not (safe_app / "_internal" / "old_lib.dll").exists()
        assert (safe_app / "dropdown_choices.json").read_text(encoding="utf-8") == "USER_CUSTOM"
        assert (safe_app / "Project" / "tree.las").read_text(encoding="utf-8") == "USER_LAS_DATA"
        assert (safe_app / "my_notes.txt").read_text(encoding="utf-8") == "KEEP_ME"
        print("[Pass] 26.C Safe portable update preserves user folders/notes and works with [brackets] in path.")

        # 26.D: Atomic save_changes (GPKG failure & locked XLSX) + orphan backup + safe rollback
        import geopandas as gpd_mod
        from shapely.geometry import Point as ShpPoint
        sec26_proj = test_dir / "sec26_atomic_proj"
        create_mock_tree_las(sec26_proj / "t" / "t_0001.las")
        create_mock_tree_las(sec26_proj / "t" / "t_0002.las")
        sec26_df = pd.DataFrame([
            {
                "FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Берёза",
                "Diam_cm": 18.0, "Height_m": 12.0, "Crown_Area_m2": 5.0,
                "Status": "Хорошее", "Comment": "", "X": 412300.0, "Y": 6123450.0, "Lat": 55.7, "Lon": 37.6,
            },
            {
                "FileName": "t_0002.las", "LifeForm": "Дерево", "Species": "Сосна",
                "Diam_cm": 22.0, "Height_m": 14.0, "Crown_Area_m2": 6.0,
                "Status": "Хорошее", "Comment": "", "X": 412310.0, "Y": 6123460.0, "Lat": 55.71, "Lon": 37.61,
            },
        ])
        sec26_df.to_csv(sec26_proj / "sec26_atomic_Tree_WGS.csv", index=False, encoding="utf-8-sig")
        gpd_mod.GeoDataFrame(
            sec26_df, geometry=[ShpPoint(37.6, 55.7), ShpPoint(37.61, 55.71)], crs="EPSG:4326"
        ).to_file(sec26_proj / "sec26_atomic_Tree_WGS.gpkg", driver="GPKG", layer="Tree")
        dm_atom = ProjectDataManager(sec26_proj)
        dm_atom.save_changes(dm_atom.df.copy())
        assert dm_atom.gpkg_path is not None and dm_atom.gpkg_path.exists()
        orig_gpkg_bytes = dm_atom.gpkg_path.read_bytes()
        orig_csv_text = dm_atom.csv_path.read_text(encoding="utf-8-sig")

        # 1) Simulate GPKG write failure -> existing GPKG & CSV must remain intact and save_changes returns False
        orig_to_file = gpd_mod.GeoDataFrame.to_file
        try:
            def _fail_to_file(*a, **kw):
                raise RuntimeError("Simulated disk full in GPKG")
            gpd_mod.GeoDataFrame.to_file = _fail_to_file
            df_mod = dm_atom.df.copy()
            df_mod.at[df_mod.index[0], "Comment"] = "SHOULD_NOT_COMMIT"
            ok_gpkg, msg_gpkg = dm_atom.save_changes(df_mod)
            assert ok_gpkg is False, f"GPKG failure must fail atomic save_changes, got {msg_gpkg}"
            assert dm_atom.gpkg_path.exists() and dm_atom.gpkg_path.read_bytes() == orig_gpkg_bytes
            assert dm_atom.csv_path.read_text(encoding="utf-8-sig") == orig_csv_text
            assert not list(sec26_proj.glob("*.tmp_*"))
        finally:
            gpd_mod.GeoDataFrame.to_file = orig_to_file

        # 2) Simulate locked XLSX -> BOTH save_changes and renumber_all_objects must abort before modifying CSV or .las files
        orig_chk_w = dm_atom._check_paths_writable
        try:
            dm_atom._check_paths_writable = lambda _paths: "Файл 'locked.xlsx' заблокирован другой программой."
            ok_lock_s, msg_lock_s = dm_atom.save_changes(dm_atom.df.copy())
            assert ok_lock_s is False and "заблокирован" in msg_lock_s
            ok_lock_r, msg_lock_r = dm_atom.renumber_all_objects()
            assert ok_lock_r is False and "заблокирован" in msg_lock_r
            assert (sec26_proj / "t" / "t_0001.las").exists()
        finally:
            dm_atom._check_paths_writable = orig_chk_w

        # 3) Untracked orphan file at renumber destination must be moved to _orphans_backup_* instead of deleted
        orphan_slot = sec26_proj / "b" / "b_0001.las"
        orphan_slot.parent.mkdir(parents=True, exist_ok=True)
        orphan_slot.write_text("UNTRACKED_ORPHAN", encoding="utf-8")
        # Row 0 (t_0001) -> change class to 'b' (there are no existing 'b' rows, so it takes b_0001.las)
        ok_orph, msg_orph = dm_atom.change_object_class(0, "b")
        assert ok_orph is True, f"change_object_class should succeed while backing up orphan: {msg_orph}"
        orphan_baks = list(sec26_proj.glob("_orphans_backup_*/b/b_0001.las"))
        assert len(orphan_baks) == 1 and orphan_baks[0].read_text(encoding="utf-8") == "UNTRACKED_ORPHAN"

        # 4) Failed rollback preserves _tmp_ren_* directory when files remain stuck inside it
        import attribute_model as am_mod
        orig_move = am_mod.shutil.move
        move_calls = {"n": 0}
        try:
            def _failing_move(src, dst):
                move_calls["n"] += 1
                s_str = str(src)
                # Fail Phase 2 first move, and also fail moving staged files back from _tmp_ren_
                if "_tmp_ren_" in s_str:
                    raise PermissionError("Simulated lock during phase 2 and rollback")
                return orig_move(src, dst)
            am_mod.shutil.move = _failing_move
            ok_rb, msg_rb = dm_atom.change_object_class(0, "a")
            assert ok_rb is False and "_tmp_ren_" in msg_rb, f"Expected _tmp_ren_ preservation notice, got: {msg_rb}"
            preserved_tmp = list(sec26_proj.glob("_tmp_ren_*"))
            assert len(preserved_tmp) == 1 and any(preserved_tmp[0].rglob("*")), "Non-empty _tmp_ren_ must NOT be deleted on failed rollback!"
        finally:
            am_mod.shutil.move = orig_move
        print("[Pass] 26.D Atomic save_changes, lock pre-check, orphan preservation, and safe rollback verified.")

        # 26.E: 3D Eraser performance fixes (auto_update=False, float32 cache, throttled drag, 200k cloud)
        pcv_perf = win.point_cloud_view
        perf_las = test_dir / "sec26_200k.las"
        hdr_200k = laspy.LasHeader(point_format=3, version="1.2")
        hdr_200k.offsets = [0.0, 0.0, 0.0]
        hdr_200k.scales = [0.001, 0.001, 0.001]
        n_200k = 200_000
        las_200k = laspy.LasData(hdr_200k)
        las_200k.x = np.linspace(-1.0, 1.0, n_200k)
        las_200k.y = np.zeros(n_200k)
        las_200k.z = np.linspace(0.0, 10.0, n_200k)
        las_200k.write(str(perf_las))

        pcv_perf.load_las(perf_las)
        app.processEvents()
        assert getattr(pcv_perf, "_orig_points_f32", None) is not None and pcv_perf._orig_points_f32.dtype == np.float32
        assert pcv_perf._orig_points_f32.shape == (n_200k, 3)

        pcv_perf.btn_eraser.setChecked(True)
        pcv_perf.combo_slice_mode.setCurrentIndex(0)
        pcv_perf.eraser_radius = 0.50
        coord_p = pv._vtk.vtkCoordinate()
        coord_p.SetCoordinateSystemToWorld()
        coord_p.SetValue(float(pcv_perf.raw_points[0][0]), float(pcv_perf.raw_points[0][1]), float(pcv_perf.raw_points[0][2]))
        disp_p = coord_p.GetComputedDisplayValue(pcv_perf.plotter.renderer)

        pcv_perf._is_erasing = True
        pcv_perf._current_stroke_indices = []
        pcv_perf._erase_at_display_pos(disp_p[0], disp_p[1], render=False, sync_mesh=False)
        assert len(pcv_perf._current_stroke_indices) > 0
        assert pcv_perf._eraser_dirty_render is True
        # Deferred mesh rebuild has NOT copied raw_points yet until finalize
        assert len(pcv_perf.raw_points) == n_200k
        pcv_perf._finalize_active_eraser_stroke()
        assert pcv_perf._eraser_dirty_render is False
        assert len(pcv_perf.raw_points) == n_200k - int(np.sum(~pcv_perf.active_mask))
        assert len(pcv_perf.raw_points) < n_200k
        pcv_perf.cancel_unsaved_eraser_edits()
        pcv_perf.btn_eraser.setChecked(False)
        print("[Pass] 26.E 3D eraser float32 cache, throttled drag flush, and 200k cloud handling verified.")

        # --- Section 27: Version 2.4.0 Project Validator, UI Persistence & Mini-Map (OSM/OTM + GPKG) ---
        print("\n--- Testing Section 27: Project Validator, UI Persistence & Mini-Map (2.4.0) ---")
        from project_validator import validate_project, ProjectValidationDialog
        from minimap_window import (
            MiniMapWindow,
            latlon_to_world_px,
            world_px_to_latlon,
            compute_tile_source,
        )

        # 27.A: Project integrity check & dialog
        sec27_val_dir = test_dir / "sec27_validator_proj"
        create_mock_tree_las(sec27_val_dir / "t" / "t_0001.las")
        create_mock_tree_las(sec27_val_dir / "t" / "t_0099.las")  # untracked orphan on disk
        (sec27_val_dir / "_tmp_ren_deadbeef").mkdir(parents=True, exist_ok=True)
        (sec27_val_dir / "photos" / "t").mkdir(parents=True, exist_ok=True)
        dummy_jpg_27 = sec27_val_dir / "photos" / "t" / "t_0001.jpg"
        cv2.imwrite(str(dummy_jpg_27), np.zeros((64, 64, 3), dtype=np.uint8))

        val_rows = [
            {
                "FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "",
                "Diam_cm": 0.0, "Height_m": 0.2, "Crown_Area_m2": 3.0,
                "Status": "Аварийное", "Comment": "", "X": 412300.0, "Y": 6123450.0,
                "Lat": 0.0, "Lon": 0.0, "photos": "",
            },
            {
                "FileName": "t_0001.las", "LifeForm": "Кустарник", "Species": "Берёза",
                "Diam_cm": 250.0, "Height_m": 65.0, "Crown_Area_m2": 4.0,
                "Status": "Хорошее", "Comment": "", "X": 0.0, "Y": 0.0,
                "Lat": 55.75, "Lon": 37.61, "photos": "photos/t/missing_photo.jpg",
            },
            {
                "FileName": "t_0002.las", "LifeForm": "Дерево", "Species": "Сосна",
                "Diam_cm": 24.0, "Height_m": 15.0, "Crown_Area_m2": 6.0,
                "Status": "Хорошее", "Comment": "", "X": 412310.0, "Y": 6123460.0,
                "Lat": 55.751, "Lon": 37.612, "photos": "",
            },
        ]
        pd.DataFrame(val_rows).to_csv(sec27_val_dir / "val_Tree_WGS.csv", index=False, encoding="utf-8-sig")
        dm_val = ProjectDataManager(sec27_val_dir)
        report_val = validate_project(dm_val)
        msgs_all = " | ".join(iss.message for iss in report_val["issues"])
        assert report_val["summary"]["errors"] >= 3  # _tmp_ren_, duplicate FileName, missing t_0002.las
        assert "_tmp_ren_deadbeef" in msgs_all
        assert "Повторяющееся имя файла" in msgs_all
        assert "Не найден файл облака точек" in msgs_all
        assert "Неучтённый файл облака" in msgs_all
        assert "Не заполнена порода" in msgs_all
        assert "Диаметр = 0 см" in msgs_all
        assert "Аномально большой диаметр" in msgs_all
        assert "Аномально большая высота" in msgs_all
        assert "Отсутствуют координаты" in msgs_all
        assert "Битая ссылка на фото" in msgs_all
        assert "Аварийное" in msgs_all

        win.load_project(sec27_val_dir)
        app.processEvents()
        val_dlg = ProjectValidationDialog(report_val, refresh_callback=lambda: validate_project(dm_val), parent=win, is_dark=True)
        assert "Проверка" in val_dlg.windowTitle() and "Валидатор" not in val_dlg.windowTitle()
        assert val_dlg.table.rowCount() == len(report_val["issues"])
        val_dlg.combo_severity.setCurrentIndex(1)  # "Ошибки"
        assert val_dlg.table.rowCount() == report_val["summary"]["errors"]
        val_dlg.combo_severity.setCurrentIndex(0)
        csv_rep_path = test_dir / "val_report.csv"
        val_dlg.export_to_csv(csv_rep_path)
        assert csv_rep_path.exists() and "Повторяющееся имя файла" in csv_rep_path.read_text(encoding="utf-8-sig")
        jumped_rows = []
        val_dlg.jump_to_row.connect(lambda r: jumped_rows.append(r))
        val_dlg.jump_to_row.connect(win.select_source_row)
        # Select first issue that has a row_index
        for idx_i, iss in enumerate(val_dlg._filtered_issues):
            if iss.row_index is not None and iss.row_index > 0:
                val_dlg.table.selectRow(idx_i)
                val_dlg._on_jump_clicked()
                break
        assert len(jumped_rows) == 1 and win._current_row_idx == jumped_rows[0]
        val_dlg.close()
        val_dlg_light = ProjectValidationDialog(report_val, parent=win, is_dark=False)
        val_dlg_light.close()
        assert hasattr(win, "btn_validate_project") and win.btn_validate_project.text() == "Проверка"
        print("[Pass] 27.A Project validator & ProjectValidationDialog verified.")

        # 27.B: UI State persistence & Recent Projects (isolated INI QSettings)
        ini_file = test_dir / "ui_state_test.ini"
        qset_test = QtCore.QSettings(str(ini_file), QtCore.QSettings.Format.IniFormat)
        win.resize(1180, 740)
        win.point_cloud_view.combo_color.setCurrentIndex(1)
        win.point_cloud_view.set_point_size(6)
        win.point_cloud_view.chk_grid.setChecked(True)
        win.table_view.setColumnWidth(0, 195)
        win.save_ui_state(qset_test)
        win._record_recent_project(sec27_val_dir, settings=qset_test)
        qset_test.sync()

        # Mutate widgets and then restore
        win.resize(980, 620)
        win.point_cloud_view.combo_color.setCurrentIndex(0)
        win.point_cloud_view.set_point_size(3)
        win.point_cloud_view.chk_grid.setChecked(False)
        win.table_view.setColumnWidth(0, 120)
        assert win.restore_ui_state(qset_test) is True
        assert win.point_cloud_view.combo_color.currentIndex() == 1
        assert win.point_cloud_view.point_size == 6
        assert win.point_cloud_view.chk_grid.isChecked() is True
        assert win.table_view.columnWidth(0) == 195
        win._rebuild_recent_projects_menu(settings=qset_test)
        assert any("sec27_validator_proj" in act.text() for act in win.menu_recent_projects.actions())
        # Restore defaults so win stays clean
        win.point_cloud_view.combo_color.setCurrentIndex(0)
        win.point_cloud_view.chk_grid.setChecked(False)
        win.reset_dock_layout()
        print("[Pass] 27.B UI state persistence, column widths, 3D prefs, and recent projects verified.")

        # 27.C: Mini-map math, overzoom, GPKG EPSG:4326 & EPSG:3857 points, and interactive sync
        wx_t, wy_t = latlon_to_world_px(55.751244, 37.618423, 18.0)
        lat_back, lon_back = world_px_to_latlon(wx_t, wy_t, 18.0)
        assert abs(lat_back - 55.751244) < 1e-6 and abs(lon_back - 37.618423) < 1e-6

        rz_osm, rx_osm, ry_osm, rrect_osm = compute_tile_source(20, 4, 8, max_native_zoom=19)
        assert (rz_osm, rx_osm, ry_osm) == (19, 2, 4)
        assert abs(rrect_osm.width() - 128.0) < 1e-6
        rz_otm, rx_otm, ry_otm, rrect_otm = compute_tile_source(19, 4, 8, max_native_zoom=17)
        assert (rz_otm, rx_otm, ry_otm) == (17, 1, 2)
        assert abs(rrect_otm.width() - 64.0) < 1e-6

        # Project with projected GPKG (EPSG:3857)
        sec27_map_proj = test_dir / "sec27_map_3857"
        create_mock_tree_las(sec27_map_proj / "t" / "t_0001.las")
        create_mock_tree_las(sec27_map_proj / "b" / "b_0001.las")
        df_map = pd.DataFrame([
            {
                "FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Берёза",
                "Diam_cm": 24.0, "Height_m": 15.0, "Crown_Area_m2": 5.0, "Status": "Хорошее",
            },
            {
                "FileName": "b_0001.las", "LifeForm": "Кустарник", "Species": "Сирень",
                "Diam_cm": 5.0, "Height_m": 2.5, "Crown_Area_m2": 2.0, "Status": "Аварийное",
            },
        ])
        df_map.to_csv(sec27_map_proj / "map_Tree_WGS.csv", index=False, encoding="utf-8-sig")
        gdf_4326 = gpd_mod.GeoDataFrame(
            df_map,
            geometry=[ShpPoint(37.6184, 55.7512), ShpPoint(37.6194, 55.7522)],
            crs="EPSG:4326",
        )
        gdf_3857 = gdf_4326.to_crs("EPSG:3857")
        gdf_3857.to_file(sec27_map_proj / "map_Tree_3857.gpkg", driver="GPKG", layer="Tree")
        dm_map = ProjectDataManager(sec27_map_proj)
        pts_3857, src_3857 = dm_map.get_map_points()
        assert len(pts_3857) == 2 and "GeoPackage" in src_3857
        assert abs(pts_3857[0]["lat"] - 55.7512) < 1e-4 and abs(pts_3857[0]["lon"] - 37.6184) < 1e-4
        assert abs(pts_3857[1]["lat"] - 55.7522) < 1e-4 and abs(pts_3857[1]["lon"] - 37.6194) < 1e-4

        win.load_project(sec27_map_proj)
        app.processEvents()
        assert hasattr(win, "btn_minimap") and win.btn_minimap.text() == "Карта"
        win.action_toggle_minimap()
        mm = win.minimap_window
        assert mm is not None and mm.isVisible() and len(mm.canvas.points) == 2
        mm.resize(600, 480)
        mm.canvas.fit_all_points()
        assert mm.canvas.zoom >= 15.0

        # Test basemap & color modes & paintEvent rendering (no network)
        for bm_idx in range(mm.combo_basemap.count()):
            mm.combo_basemap.setCurrentIndex(bm_idx)
            mm.repaint()
            app.processEvents()
        mm.combo_color_by.setCurrentIndex(1)  # По состоянию
        mm.chk_labels.setChecked(True)
        mm.repaint()

        # Test clicking point[1] on canvas selects row 1 in main window
        cx_m, cy_m = latlon_to_world_px(mm.canvas.center_lat, mm.canvas.center_lon, mm.canvas.zoom)
        sx1, sy1 = mm.canvas._point_screen_pos(mm.canvas.points[1], cx_m, cy_m)
        hit1 = mm.canvas.hit_test(QtCore.QPointF(sx1, sy1))
        assert hit1 == 1
        mm.canvas.point_clicked.emit(mm.canvas.points[hit1]["row_idx"])
        app.processEvents()
        assert win._current_row_idx == 1

        # Selecting row 0 in main table updates minimap selected_row
        win.table_view.selectRow(0)
        app.processEvents()
        assert mm.canvas.selected_row == 0

        # Smoke test on real project GPKG on disk if present
        real_proj = Path(r"C:\Vision\Project\2026-08-12_04_Komendantsky_3_GSH_crop_segm")
        if real_proj.is_dir():
            dm_real = ProjectDataManager(real_proj)
            pts_real, src_real = dm_real.get_map_points()
            rep_real = validate_project(dm_real)
            assert len(pts_real) == len(dm_real.df) and len(pts_real) > 0, "All real GPKG objects must resolve on mini-map"
            assert rep_real["summary"]["total_rows"] == len(dm_real.df)
            print(f"[Pass] Real GPKG smoke test OK ({real_proj.name}: {len(pts_real)} pts, source={src_real}).")

        mm.hide()
        print("[Pass] 27.C Mini-map math, overzoom, OSM/OTM controls, GPKG projection & sync verified.")

        # --- Section 28: Keyboard-First Workflow & v2.4.0 Bugfix Regression Suite ---
        print("\n--- Testing Section 28: Keyboard-First Workflow & v2.4.0 Refactoring ---")
        from PyQt6 import QtTest
        from ui_common import RussianPrefixCompleter, EditableDropdown

        # 28.A: RussianPrefixCompleter ё/е sibling matching (Берёза + Бересклет)
        comp_28 = RussianPrefixCompleter(COMMON_SPECIES)
        comp_28.setCompletionPrefix("бере")
        popup_matches_bere = [comp_28.completionModel().index(r, 0).data() for r in range(comp_28.completionModel().rowCount())]
        assert "Берёза" in popup_matches_bere and "Бересклет" in popup_matches_bere, (
            f"'бере' must show BOTH Берёза and Бересклет, got {popup_matches_bere}"
        )
        comp_28.setCompletionPrefix("чере")
        popup_matches_chere = [comp_28.completionModel().index(r, 0).data() for r in range(comp_28.completionModel().rowCount())]
        assert "Черёмуха" in popup_matches_chere and "Черемуха Маака" in popup_matches_chere, (
            f"'чере' must show BOTH Черёмуха and Черемуха Маака, got {popup_matches_chere}"
        )

        # Clear button / empty text hides popup & Backspace emits textChanged once
        dd_28 = EditableDropdown(COMMON_SPECIES)
        dd_28.show()
        dd_28.lineEdit().setFocus()
        app.processEvents()
        for ch in "бер":
            QtWidgets.QApplication.sendEvent(dd_28.lineEdit(), QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, 0, QtCore.Qt.KeyboardModifier.NoModifier, ch))
            app.processEvents()
        assert dd_28.completer().popup().isVisible()
        tc_count = []
        dd_28.textChanged.connect(lambda t: tc_count.append(t))
        QtWidgets.QApplication.sendEvent(dd_28.lineEdit(), QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_Backspace, QtCore.Qt.KeyboardModifier.NoModifier, ""))
        app.processEvents()
        assert len(tc_count) == 1, f"Backspace should emit textChanged once, got {len(tc_count)}"
        dd_28.setEditText("")
        app.processEvents()
        assert not dd_28.completer().popup().isVisible(), "Clearing text must hide completer popup"
        dd_28.close()
        print("[Pass] 28.A RussianPrefixCompleter ё/е siblings, clear-button popup hide & single-emit Backspace verified.")

        # 28.B: Keyboard-First focus return after Enter across ALL inspector fields & search
        sec28_proj = test_dir / "sec28_kbd_proj"
        create_mock_tree_las(sec28_proj / "t" / "t_0001.las")
        create_mock_tree_las(sec28_proj / "t" / "t_0002.las")
        create_mock_tree_las(sec28_proj / "t" / "t_0003.las")
        (sec28_proj / "photos" / "t").mkdir(parents=True, exist_ok=True)
        for p_n in ("t_0001_1.jpg", "t_0001_2.jpg"):
            cv2.imwrite(str(sec28_proj / "photos" / "t" / p_n), np.full((64, 64, 3), 128, dtype=np.uint8))

        # Also test semicolon CSV delimiter loading on a separate CSV project
        semi_proj = test_dir / "sec28_semi_csv"
        create_mock_tree_las(semi_proj / "t" / "t_0001.las")
        (semi_proj / "semi_Tree_WGS.csv").write_text(
            "FileName;LifeForm;Species;Diam_cm;Height_m;Crown_Area_m2;Status\n"
            "t_0001.las;Дерево;Берёза;18,5;12,0;4,5;Хорошее\n",
            encoding="utf-8-sig",
        )
        dm_semi = ProjectDataManager(semi_proj)
        assert len(dm_semi.df) == 1 and dm_semi.df.iloc[0]["Species"] == "Берёза"
        assert abs(float(dm_semi.df.iloc[0]["Diam_cm"]) - 18.5) < 1e-6

        # Test get_class_of_row LifeForm fallback when filename has no class prefix
        nofn_proj = test_dir / "sec28_nofn_proj"
        nofn_proj.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([
            {"FileName": "sample_99.las", "LifeForm": "Кустарник", "Species": "Сирень", "Diam_cm": 3.0, "Height_m": 2.0, "Crown_Area_m2": 1.0, "Status": "Хорошее"}
        ]).to_csv(nofn_proj / "nofn_Tree_WGS.csv", index=False, encoding="utf-8-sig")
        dm_nofn = ProjectDataManager(nofn_proj)
        assert dm_nofn.get_class_of_row(0) == "b", f"Expected LifeForm fallback 'b', got {dm_nofn.get_class_of_row(0)}"

        pd.DataFrame([
            {"FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Берёза", "Diam_cm": 20.0, "Height_m": 14.0, "Crown_Area_m2": 5.0, "Status": "Хорошее"},
            {"FileName": "t_0002.las", "LifeForm": "Дерево", "Species": "Сосна", "Diam_cm": 30.0, "Height_m": 18.0, "Crown_Area_m2": 6.0, "Status": "Хорошее"},
            {"FileName": "t_0003.las", "LifeForm": "Дерево", "Species": "Ель", "Diam_cm": 25.0, "Height_m": 16.0, "Crown_Area_m2": 5.5, "Status": "Хорошее"},
        ]).to_csv(sec28_proj / "sec28_Tree_WGS.csv", index=False, encoding="utf-8-sig")

        win.load_project(sec28_proj)
        win.show()
        win.activateWindow()
        app.processEvents()

        # Verify EditableDropdown works even when OS sends Enter directly to focusWidget() (EditableDropdown proxy)
        win.insp_species.setFocus()
        win.insp_species.setText("")
        app.processEvents()
        for ch in "бер":
            QtWidgets.QApplication.sendEvent(win.insp_species.lineEdit(), QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, 0, QtCore.Qt.KeyboardModifier.NoModifier, ch))
            app.processEvents()
        assert win.insp_species.completer().popup().isVisible()
        QtTest.QTest.keyClick(app.focusWidget(), QtCore.Qt.Key.Key_Return)
        app.processEvents()
        assert not win._is_text_input_focused() and app.focusWidget() is win.table_view, (
            f"Enter on EditableDropdown focusWidget must return focus to table_view, got {type(app.focusWidget()).__name__}"
        )

        # Immediately navigate rows & photos using keys after Enter!
        QtTest.QTest.keyClick(app.focusWidget(), QtCore.Qt.Key.Key_S)
        app.processEvents()
        assert win._current_row_idx == 1, f"Expected row 1 after S, got {win._current_row_idx}"
        QtTest.QTest.keyClick(app.focusWidget(), QtCore.Qt.Key.Key_W)
        app.processEvents()
        assert win._current_row_idx == 0, f"Expected row 0 after W, got {win._current_row_idx}"
        QtTest.QTest.keyClick(app.focusWidget(), QtCore.Qt.Key.Key_D)
        app.processEvents()
        assert win.photo_view.current_index == 1, "D key must advance to photo 2"
        QtTest.QTest.keyClick(app.focusWidget(), QtCore.Qt.Key.Key_A)
        app.processEvents()
        assert win.photo_view.current_index == 0, "A key must return to photo 1"

        # Verify ALL other inspector & search widgets return focus on Enter / Escape!
        for wname, inp in [
            ("insp_species(custom)", win.insp_species),
            ("insp_habitus", win.insp_habitus),
            ("insp_crown_defects", win.insp_crown_defects),
            ("insp_stem_defects", win.insp_stem_defects),
            ("insp_diam", win.insp_diam),
            ("insp_height", win.insp_height),
            ("insp_crown", win.insp_crown),
            ("insp_status", win.insp_status),
            ("insp_comment", win.insp_comment),
            ("search_edit", win.search_edit),
        ]:
            inp.setFocus()
            app.processEvents()
            QtTest.QTest.keyClick(app.focusWidget(), QtCore.Qt.Key.Key_Return)
            app.processEvents()
            assert not win._is_text_input_focused(), f"Enter in {wname} must return focus to navigation!"
            assert app.focusWidget() is win.table_view, f"Expected table_view after Enter in {wname}, got {app.focusWidget()}"

        # SpinBox Up arrow adjusts value (not stolen by table navigation!)
        win.insp_diam.setValue(20.0)
        win.insp_diam.setFocus()
        app.processEvents()
        QtTest.QTest.keyClick(app.focusWidget(), QtCore.Qt.Key.Key_Up)
        app.processEvents()
        assert win.insp_diam.value() > 20.0 and win._current_row_idx == 0, "Up inside SpinBox must increment SpinBox, not move row!"
        QtTest.QTest.keyClick(app.focusWidget(), QtCore.Qt.Key.Key_Escape)
        app.processEvents()
        assert app.focusWidget() is win.table_view, "Escape in SpinBox must return focus to table_view"

        # Keyboard-only quick-jump: Enter -> insp_species, Shift+Enter -> insp_diam
        QtTest.QTest.keyClick(win.table_view, QtCore.Qt.Key.Key_Return)
        app.processEvents()
        assert app.focusWidget() is win.insp_species or app.focusWidget() is win.insp_species.lineEdit()
        QtTest.QTest.keyClick(app.focusWidget(), QtCore.Qt.Key.Key_Escape)
        app.processEvents()
        QtTest.QTest.keyClick(win.table_view, QtCore.Qt.Key.Key_Return, QtCore.Qt.KeyboardModifier.ShiftModifier)
        app.processEvents()
        assert app.focusWidget() is win.insp_diam
        QtTest.QTest.keyClick(app.focusWidget(), QtCore.Qt.Key.Key_Escape)
        app.processEvents()
        assert app.focusWidget() is win.table_view

        # Russian layout on Plotter (Ц/Ы) + Russian custom binding ('й' -> 'Q')
        ok_q, _ = win.add_custom_binding("Q", "Species", "Липа", show_warning=False, save=False)
        assert ok_q
        win.point_cloud_view.plotter.setFocus()
        app.processEvents()
        QtWidgets.QApplication.sendEvent(
            win.point_cloud_view.plotter,
            QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, 0x042B, QtCore.Qt.KeyboardModifier.NoModifier, "ы"),
        )
        app.processEvents()
        assert win._current_row_idx == 1, f"Russian Ы with 3D plotter focused must move to row 1, got {win._current_row_idx}"
        QtWidgets.QApplication.sendEvent(
            win.point_cloud_view.plotter,
            QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, 0x0419, QtCore.Qt.KeyboardModifier.NoModifier, "й"),
        )
        app.processEvents()
        assert win.table_model.get_row_dict(1)["Species"] == "Липа", "Russian 'Й' must trigger 'Q' custom binding!"
        win.clear_custom_bindings(save=False)

        # Filter ё/е search + active row stays visible mid-edit when dynamicSortFilter=False
        win.search_edit.setText("береза")
        win._apply_search_filter()
        assert win.proxy_model.rowCount() == 1 and win._current_row_idx == 0
        win.insp_species.setText("Сосна_временно")
        app.processEvents()
        assert win._current_row_idx == 0 and win.proxy_model.rowCount() == 1, "Active filtered row must not vanish mid-typing!"
        win.search_edit.setText("")
        win._apply_search_filter()

        # Debounced auto-save & re-entrancy
        win.set_auto_save(True, save_settings=False)
        win.insp_comment.setPlainText("Отложенное_28")
        assert win._pending_auto_save is True
        win.flush_auto_save()
        assert not win.table_model.is_dirty
        win.set_auto_save(False, save_settings=False)

        # Reset_erased_points Undo/Redo polarity test
        pcv28 = win.point_cloud_view
        assert pcv28.raw_points is not None and len(pcv28.raw_points) > 10
        n_before28 = len(pcv28.raw_points)
        c28 = pv._vtk.vtkCoordinate()
        c28.SetCoordinateSystemToWorld()
        c28.SetValue(float(pcv28.raw_points[0][0]), float(pcv28.raw_points[0][1]), float(pcv28.raw_points[0][2]))
        d28 = c28.GetComputedDisplayValue(pcv28.plotter.renderer)
        pcv28._is_erasing = True
        pcv28._erase_at_display_pos(d28[0], d28[1], render=False)
        pcv28._finalize_active_eraser_stroke()
        n_erased28 = len(pcv28.raw_points)
        assert n_erased28 < n_before28
        pcv28.reset_erased_points()
        assert len(pcv28.raw_points) == n_before28
        pcv28.undo_eraser()
        assert len(pcv28.raw_points) == n_erased28, "Ctrl+Z after reset_erased_points() must re-apply the erased state!"
        pcv28.redo_eraser()
        assert len(pcv28.raw_points) == n_before28, "Ctrl+Y after undoing reset must restore all points again!"
        pcv28.discard_unsaved_changes()

        # Updater strict asset mode & fail-closed SHA256
        assert upd_mod.select_release_asset(mock_assets, prefer_installer=True, strict=True)["name"].endswith(".exe")
        only_zip = [a for a in mock_assets if a["name"].endswith(".zip")]
        assert upd_mod.select_release_asset(only_zip, prefer_installer=True, strict=True) is None

        print("[Pass] Section 28 Keyboard-First UX, Focus Return, ё/е Completer, CSV, Debounce & Undo Polarity verified.")

        # --- Section 29: Version 2.4.1 GUI Deduplication & 16-Chapter User Guide ---
        print("\n--- Testing Section 29: Version 2.4.1 GUI Deduplication & 16-Chapter Help ---")
        menu_titles = [act.text().replace("&", "") for act in win.menuBar().actions() if act.menu() is not None]
        assert menu_titles == ["Файл", "Вид", "Справка"], f"Unexpected menubar titles: {menu_titles}"

        help_menu = [act.menu() for act in win.menuBar().actions() if act.text().replace("&", "") == "Справка"][0]
        help_texts = [a.text() for a in help_menu.actions() if not a.isSeparator()]
        assert "Горячие клавиши..." not in help_texts
        assert "Справка по назначению клавиш..." not in help_texts
        assert any("руководство пользователя" in t.lower() for t in help_texts)

        assert not hasattr(win, "insp_life_form")
        assert not hasattr(win, "btn_theme")
        assert not hasattr(win, "btn_reset_docks")
        assert not hasattr(win.photo_view, "lbl_title")
        assert not hasattr(win.point_cloud_view, "lbl_top_title")
        assert not hasattr(win.point_cloud_view, "slider_point_size")
        assert not hasattr(win.point_cloud_view, "slider_eraser_radius")
        assert win.lbl_project_info.parent() is win.statusBar()

        # Progressive disclosure for grid step
        win.point_cloud_view.chk_grid.setChecked(False)
        app.processEvents()
        assert win.point_cloud_view.lbl_grid_step.isHidden() is True
        assert win.point_cloud_view.combo_grid_step.isHidden() is True
        win.point_cloud_view.chk_grid.setChecked(True)
        app.processEvents()
        assert win.point_cloud_view.lbl_grid_step.isHidden() is False
        assert win.point_cloud_view.combo_grid_step.isHidden() is False
        win.point_cloud_view.chk_grid.setChecked(False)

        # Eraser reset vs restore backup disambiguation
        assert win.point_cloud_view.btn_eraser_reset.text() == "Сбросить правки"
        assert win.point_cloud_view.btn_eraser_restore_bak.text() == "Вернуть исходное"
        assert win.point_cloud_view.btn_eraser_reset.isEnabled() is False

        # Expanded 16-chapter UserGuideDialog
        import re as _re
        from vision_app import UserGuideDialog
        guide_dlg = UserGuideDialog(win, is_dark=True)
        chapters = guide_dlg._chapters()
        assert len(chapters) == 16, f"Expected 16 help chapters, got {len(chapters)}"
        assert guide_dlg.toc_list.count() == 16
        expected_anchors = [f"sec{i}" for i in range(1, 17)]
        assert [c[0] for c in chapters] == expected_anchors
        valid_anchors = set(expected_anchors)
        for ch_anchor, _ch_title, ch_html in chapters:
            for linked in _re.findall(r'href=["\']#([^"\']+)["\']', ch_html):
                assert linked in valid_anchors, f"Broken internal link #{linked} in {ch_anchor}"
        full_help_lower = guide_dlg.browser.toPlainText().lower()
        for bad_term in (
            "биндинг", "пресет", "валидатор", "хоткей", "тулбар",
            "тайл", "оверлей", "бэкап", "драг", "дефолт",
            "зум", "фича", "баг", "скролл", "попап", "воркфлоу",
        ):
            assert bad_term not in full_help_lower, f"Unexpected anglicism in help: {bad_term}"
        for required_topic in (
            "объединить", "наложить исходное облако", "geotiff", "mbtiles",
            "спутник (esri)", ".vision_merged_backup_", "scene_index",
            "типовые сценарии", "частые вопросы", "vision.log",
            "замечания", "имя + порода",
        ):
            assert required_topic in full_help_lower, f"Missing expected help topic: {required_topic}"
        guide_dlg.show_section("sec10")
        assert guide_dlg.toc_list.currentRow() == 9
        guide_dlg._on_anchor_clicked(QtCore.QUrl("#sec13"))
        assert guide_dlg.toc_list.currentRow() == 12
        guide_dlg.search_edit.setText("мини-карты")
        guide_dlg._find_next()
        assert "мини-карты" in full_help_lower
        assert "из" in guide_dlg.lbl_search_status.text()
        guide_dlg.close()
        print("[Pass] Section 29 GUI Deduplication & 16-Chapter UserGuideDialog verified.")

        # --- Section 30: "Часть" (p/) Section Move, Filtering & Validation ---
        print("\n--- Testing Section 30: 'Часть' (p/) Section ---")
        part_proj = test_dir / "part_proj"
        (part_proj / "t").mkdir(parents=True, exist_ok=True)
        (part_proj / "photos" / "t").mkdir(parents=True, exist_ok=True)
        for idx_t in (1, 2):
            hdr_t = laspy.LasHeader(point_format=3, version="1.2")
            hdr_t.offsets = np.array([100.0, 200.0, 10.0])
            hdr_t.scales = np.array([0.001, 0.001, 0.001])
            las_t = laspy.LasData(hdr_t)
            las_t.x = np.array([100.0 + idx_t * 5.0, 100.5 + idx_t * 5.0])
            las_t.y = np.array([200.0, 200.5])
            las_t.z = np.array([10.0, 15.0])
            las_t.write(str(part_proj / "t" / f"t_{idx_t:04d}.las"))
            (part_proj / "photos" / "t" / f"t_{idx_t:04d}.jpg").write_bytes(b"JPG")

        pd.DataFrame([
            {"FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Сосна", "Diam_cm": 24.0, "Height_m": 5.0, "Crown_Area_m2": 2.0, "Status": "Хорошее", "Lat": 60.0, "Lon": 30.0},
            {"FileName": "t_0002.las", "LifeForm": "Дерево", "Species": "Берёза", "Diam_cm": 18.0, "Height_m": 5.0, "Crown_Area_m2": 2.0, "Status": "Хорошее", "Lat": 60.001, "Lon": 30.001},
        ]).to_csv(part_proj / "part_proj_Tree_WGS.csv", index=False)

        win.load_project(part_proj)
        assert win.combo_class_filter.findText("Часть (p)") >= 0
        assert win.insp_class.findData("p") >= 0
        win.table_view.selectRow(0)
        app.processEvents()
        win.change_current_object_class("p")
        assert (part_proj / "p" / "p_0001.las").exists()
        assert (part_proj / "photos" / "p" / "p_0001.jpg").exists()
        assert not (part_proj / "t" / "t_0002.las").exists()
        assert (part_proj / "t" / "t_0001.las").exists()

        part_idx = win.combo_class_filter.findText("Часть (p)")
        win.combo_class_filter.setCurrentIndex(part_idx)
        app.processEvents()
        assert win.proxy_model.rowCount() == 1
        fn_filtered = str(win.proxy_model.index(0, 0).data() or "")
        assert fn_filtered == "p_0001.las", f"Expected p_0001.las, got {fn_filtered}"
        win.combo_class_filter.setCurrentIndex(0)
        app.processEvents()

        val_part = validate_project(win.project_manager, win.table_model.get_dataframe())
        assert val_part["summary"]["errors"] == 0, f"Unexpected errors: {val_part['issues']}"
        print("[Pass] Section 30 'Часть' (p/) move, filtering & validation verified.")

        # --- Section 31: Scene Cloud Detection, Spatial Index & Viewer Overlay ---
        print("\n--- Testing Section 31: Scene Cloud Overlay & Spatial Index ---")
        from scene_cloud_index import build_scene_index, SceneCloudIndex
        scene_proj = test_dir / "scene_proj"
        (scene_proj / "t").mkdir(parents=True, exist_ok=True)
        # Создаём исходную сцену в корне проекта (20x20 м вокруг дерева в 1000, 2000)
        hdr_s = laspy.LasHeader(point_format=3, version="1.2")
        hdr_s.offsets = np.array([1000.0, 2000.0, 50.0])
        hdr_s.scales = np.array([0.001, 0.001, 0.001])
        las_s = laspy.LasData(hdr_s)
        gx, gy = np.meshgrid(np.linspace(985.0, 1015.0, 31), np.linspace(1985.0, 2015.0, 31))
        las_s.x = gx.ravel()
        las_s.y = gy.ravel()
        las_s.z = np.full(gx.size, 52.0)
        las_s.intensity = np.full(gx.size, 12345, dtype=np.uint16)
        las_s.red = np.full(gx.size, 100 * 256, dtype=np.uint16)
        las_s.green = np.full(gx.size, 180 * 256, dtype=np.uint16)
        las_s.blue = np.full(gx.size, 60 * 256, dtype=np.uint16)
        scene_laz_path = scene_proj / "full_scene.laz"
        las_s.write(str(scene_laz_path))

        # Дерево t_0001 в центре (1000, 2000)
        hdr_obj = laspy.LasHeader(point_format=3, version="1.2")
        hdr_obj.offsets = np.array([1000.0, 2000.0, 50.0])
        hdr_obj.scales = np.array([0.001, 0.001, 0.001])
        las_o = laspy.LasData(hdr_obj)
        las_o.x = np.array([999.5, 1000.5, 1000.0])
        las_o.y = np.array([1999.5, 2000.5, 2000.0])
        las_o.z = np.array([50.0, 54.0, 51.3])
        las_o.write(str(scene_proj / "t" / "t_0001.las"))
        pd.DataFrame([
            {"FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Сосна", "Diam_cm": 20.0, "Height_m": 4.0, "Crown_Area_m2": 1.0, "Status": "Хорошее"}
        ]).to_csv(scene_proj / "scene_Tree_WGS.csv", index=False)

        mgr_s = ProjectDataManager(scene_proj)
        assert mgr_s.scene_cloud_path is not None and mgr_s.scene_cloud_path.name == "full_scene.laz"
        val_scene = validate_project(mgr_s)
        orphan_msgs = [iss.message for iss in val_scene["issues"] if "full_scene.laz" in iss.filename or "full_scene.laz" in iss.message]
        assert not orphan_msgs, f"Root scene cloud should not be flagged as orphan: {orphan_msgs}"

        idx_cache = test_dir / "_scene_cache"
        idx_dir = build_scene_index(scene_laz_path, cache_root=idx_cache, cell_size=2.0)
        assert idx_dir is not None
        sc_idx = SceneCloudIndex(idx_dir)
        assert sc_idx.has_rgb is True and sc_idx.has_intensity is True
        pts_small, rgb_small, int_small = sc_idx.query_cylinder_with_attrs(1000.0, 2000.0, 50.0, radius_m=1.5)
        pts_large = sc_idx.query_cylinder(1000.0, 2000.0, 50.0, radius_m=10.0)
        assert 0 < len(pts_small) < len(pts_large), f"Expected monotonic radius query, got {len(pts_small)} vs {len(pts_large)}"
        assert rgb_small is not None and rgb_small.shape == (len(pts_small), 3)
        assert int(rgb_small[0, 0]) == 100 and int(rgb_small[0, 1]) == 180 and int(rgb_small[0, 2]) == 60
        assert int_small is not None and len(int_small) == len(pts_small) and int(int_small[0]) == 12345
        assert float(np.max(np.hypot(pts_small[:, 0], pts_small[:, 1]))) <= 1.501
        assert abs(float(np.mean(pts_small[:, 2])) - 2.0) < 0.05

        pcv = win.point_cloud_view
        pcv.shutdown_scene_index()
        pcv._scene_index = sc_idx
        pcv.scene_cloud_path = scene_laz_path
        pcv.load_las(scene_proj / "t" / "t_0001.las")
        pcv._update_scene_overlay_controls_visibility()
        assert pcv.btn_scene_overlay.isHidden() is False
        assert pcv.spin_scene_radius.isHidden() is True
        assert pcv.combo_scene_color.isHidden() is True
        assert pcv.spin_scene_radius.minimum() == 0.1
        assert pcv.spin_scene_radius.maximum() == 20.0

        pcv.set_scene_overlay_radius(6.0)
        pcv.btn_scene_overlay.setChecked(True)
        app.processEvents()
        assert pcv.spin_scene_radius.isHidden() is False
        assert pcv.combo_scene_color.isHidden() is False
        assert "scene_overlay" in pcv.plotter.actors
        assert pcv._scene_raw_points is not None and len(pcv._scene_raw_points) > 0

        # Переключение всех 4 режимов раскраски наложенного облака
        for mode_code in ("rgb", "height", "intensity", "contrast"):
            c_idx = pcv.combo_scene_color.findData(mode_code)
            assert c_idx >= 0, f"Color mode {mode_code} missing in combo_scene_color"
            pcv.combo_scene_color.setCurrentIndex(c_idx)
            app.processEvents()
            assert pcv.scene_overlay_color_mode == mode_code
            assert "scene_overlay" in pcv.plotter.actors

        # Проверка сохранения и восстановления режима цвета и радиуса в QSettings
        tmp_ini = test_dir / "scene_ui.ini"
        tmp_settings = QtCore.QSettings(str(tmp_ini), QtCore.QSettings.Format.IniFormat)
        pcv.set_scene_overlay_color_mode("rgb")
        pcv.set_scene_overlay_radius(12.5)
        win.save_ui_state(tmp_settings)
        tmp_settings.sync()
        pcv.set_scene_overlay_color_mode("contrast")
        pcv.set_scene_overlay_radius(2.0)
        win.restore_ui_state(tmp_settings)
        assert pcv.scene_overlay_color_mode == "rgb"
        assert abs(pcv.scene_overlay_radius - 12.5) < 0.05

        # Проверка фильтрации наложения в горизонтальном срезе Z=2.0 м
        idx_h = pcv.combo_slice_mode.findData("horizontal")
        pcv.combo_slice_mode.setCurrentIndex(idx_h)
        pcv.spin_slice_pos.setValue(2.0)
        app.processEvents()
        assert "scene_overlay" in pcv.plotter.actors

        pcv.btn_scene_overlay.setChecked(False)
        app.processEvents()
        assert "scene_overlay" not in pcv.plotter.actors
        assert pcv.spin_scene_radius.isHidden() is True
        assert pcv.combo_scene_color.isHidden() is True
        pcv.shutdown_scene_index()
        print("[Pass] Section 31 Scene Cloud detection, Spatial Index & Viewer Overlay verified.")

        # --- Section 32: Custom Basemaps, Species/Diameter Styles, Labels & Hidden Edge Cases ---
        print("\n--- Testing Section 32: Custom Basemaps, Species/Diameter Styles & Hidden Edge Cases ---")
        import sqlite3 as _sq3
        import threading as _threading
        from PIL import Image as _PilImg
        from map_basemaps import (
            CustomBasemapEntry,
            MbtilesReader,
            MissingCrsError,
            build_entry_from_mbtiles,
            build_entry_from_raster,
            discover_project_basemaps,
            format_xyz_url,
            load_external_gpkg_points,
            load_raster_pixmap,
            read_raster_georef,
            validate_xyz_url_template,
        )
        from map_styles import (
            DEFAULT_DIAMETER_BINS,
            EMPTY_VALUE_COLOR,
            MapStyleConfig,
            default_species_color,
            normalize_diameter_bins,
        )
        from minimap_window import CustomBasemapsDialog, MapStyleDialog, TileManager
        from scene_cloud_index import cleanup_old_format_indexes, get_scene_index_dir

        sec32_dir = test_dir / "sec32_map_features"
        sec32_dir.mkdir(parents=True, exist_ok=True)

        # 32.1 GeoTIFF with GeoKeys (EPSG:32636) + PNG with .pgw/.prj + rotated worldfile + MissingCrsError
        tif_path = sec32_dir / "ortho_32636.tif"
        _PilImg.fromarray(np.full((64, 64, 3), 120, dtype=np.uint8), mode="RGB").save(
            tif_path,
            tiffinfo={
                33550: (2.0, 2.0, 0.0),
                33922: (0.0, 0.0, 0.0, 350000.0, 6650000.0, 0.0),
                34735: (1, 1, 0, 1, 3072, 0, 1, 32636),
            },
        )
        geo_tif = read_raster_georef(tif_path)
        assert geo_tif["crs_label"] == "EPSG:32636"
        assert 59.0 < geo_tif["bounds_wgs84"][0] < 61.0 and 29.0 < geo_tif["bounds_wgs84"][2] < 32.0
        pm_tif = load_raster_pixmap(tif_path, max_dim=128)
        assert not pm_tif.isNull() and pm_tif.width() == 64

        png_rot = sec32_dir / "rotated.png"
        _PilImg.fromarray(np.full((40, 60, 4), 200, dtype=np.uint8), mode="RGBA").save(png_rot)
        (sec32_dir / "rotated.pgw").write_text("1.5\n0.4\n0.4\n-1.5\n350100.0\n6650100.0\n", encoding="utf-8")
        (sec32_dir / "rotated.prj").write_text(
            'PROJCS["WGS 84 / UTM zone 36N",GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563]],'
            'PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],'
            'PARAMETER["latitude_of_origin",0],PARAMETER["central_meridian",33],PARAMETER["scale_factor",0.9996],'
            'PARAMETER["false_easting",500000],PARAMETER["false_northing",0],UNIT["metre",1]]',
            encoding="utf-8",
        )
        geo_rot = read_raster_georef(png_rot)
        assert geo_rot["rotated"] is True and len(geo_rot["corners_wgs84"]) == 4

        png_nocrs = sec32_dir / "no_crs.png"
        _PilImg.fromarray(np.zeros((20, 20, 3), dtype=np.uint8), mode="RGB").save(png_nocrs)
        (sec32_dir / "no_crs.pgw").write_text("1.0\n0.0\n0.0\n-1.0\n4187000.0\n7509000.0\n", encoding="utf-8")
        raised_missing = False
        try:
            read_raster_georef(png_nocrs)
        except MissingCrsError:
            raised_missing = True
        assert raised_missing, "Expected MissingCrsError for projected raster without PRJ"
        geo_exp = read_raster_georef(png_nocrs, explicit_crs="EPSG:3857")
        assert geo_exp["crs_label"] == "EPSG:3857"

        # 32.2 MBTiles (including auto bounds when metadata bounds omitted + TMS flip + Windows file unlock)
        mb_path = sec32_dir / "local_plan.mbtiles"
        tile_buf = QtCore.QBuffer()
        tile_buf.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
        QtGui.QPixmap(32, 32).save(tile_buf, "PNG")
        tile_blob = bytes(tile_buf.data())
        tile_buf.close()

        z_mb, x_mb, y_xyz_mb = 16, 38327, 19060  # СПб примерно (60N, 30.3E)
        y_tms_mb = (1 << z_mb) - 1 - y_xyz_mb
        con_mb = _sq3.connect(str(mb_path))
        con_mb.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
        con_mb.execute("CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB)")
        con_mb.execute("INSERT INTO metadata VALUES ('name', 'План участка'), ('format', 'png')")
        con_mb.execute("INSERT INTO tiles VALUES (?, ?, ?, ?)", (z_mb, x_mb, y_tms_mb, tile_blob))
        con_mb.commit()
        con_mb.close()

        mb_entry = build_entry_from_mbtiles(mb_path)
        assert mb_entry.title == "План участка" and mb_entry.bounds_wgs84 is not None
        assert 59.0 < mb_entry.bounds_wgs84[0] < 61.0
        mb_reader = MbtilesReader(mb_path)
        assert mb_reader.get_tile(z_mb, x_mb, y_xyz_mb) is not None
        assert mb_reader.get_tile(z_mb, x_mb, y_xyz_mb + 1) is None
        mb_reader.close()

        # 32.3 XYZ/TMS URL validation & formatting
        assert validate_xyz_url_template("https://tile.example.org/{z}/{x}/{y}.png")[0] is True
        assert validate_xyz_url_template("https://tile.example.org/{z}/{x}/{-y}.png")[0] is True
        assert validate_xyz_url_template("file:///C:/tiles/{z}/{x}/{y}.png")[0] is False
        assert validate_xyz_url_template("https://tile.example.org/{x}/{y}.png")[0] is False
        assert format_xyz_url("https://a.org/{z}/{x}/{-y}.png", 3, 2, 1) == "https://a.org/3/2/6.png"
        assert format_xyz_url("https://a.org/{z}/{x}/{y}.png", 3, 2, 1, tms_y=True) == "https://a.org/3/2/6.png"

        # 32.4 Project auto-discovery of basemaps/ & validator skips basemaps/
        bm_proj = sec32_dir / "proj_with_bm"
        create_mock_tree_las(bm_proj / "t" / "t_0001.las")
        df_bm = pd.DataFrame([{
            "FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Берёза повислая",
            "Diam_cm": 24.0, "Height_m": 15.0, "Crown_Area_m2": 5.0, "Status": "Хорошее",
            "Lat": 59.95, "Lon": 30.30,
        }, {
            "FileName": "t_0002.las", "LifeForm": "Дерево", "Species": "Сосна обыкновенная",
            "Diam_cm": 42.5, "Height_m": 21.0, "Crown_Area_m2": 6.0, "Status": "Аварийное",
            "Lat": 59.95001, "Lon": 30.30001,
        }])
        create_mock_tree_las(bm_proj / "t" / "t_0002.las")
        (bm_proj / "photos").mkdir(parents=True, exist_ok=True)
        df_bm.to_csv(bm_proj / "proj_Tree_WGS.csv", index=False, encoding="utf-8-sig")
        (bm_proj / "basemaps").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tif_path, bm_proj / "basemaps" / "ortho.tif")
        shutil.copyfile(mb_path, bm_proj / "basemaps" / "local.mbtiles")
        # Картинка без world-файла должна быть проигнорирована
        _PilImg.fromarray(np.zeros((16, 16, 3), dtype=np.uint8)).save(bm_proj / "basemaps" / "unreferenced.png")

        discovered = discover_project_basemaps(bm_proj)
        assert len(discovered) == 2 and all(e.from_project for e in discovered)
        dm_bm = ProjectDataManager(bm_proj)
        rep_bm = validate_project(dm_bm)
        assert not any("basemaps" in iss.message.lower() for iss in rep_bm["issues"])

        # 32.5 Species color/label config, diameter bins, anti-overlap labels & persistence
        assert default_species_color("Берёза повислая") == default_species_color("  береза   ПОВИСЛАЯ ")
        assert default_species_color("") == EMPTY_VALUE_COLOR
        norm_bins = normalize_diameter_bins([
            {"max_cm": 40, "color": "#abcdef", "label": ""},
            {"max_cm": 15, "color": "badhex", "label": ""},
            {"max_cm": 15, "color": "#112233", "label": "до 15"},
            {"max_cm": -5, "color": "#000000", "label": "bad"},
            {"max_cm": None, "color": "#ef476f", "label": "свыше 40"},
        ])
        assert len(norm_bins) == 3 and norm_bins[0]["max_cm"] == 15.0 and norm_bins[2]["max_cm"] is None

        style_cfg = MapStyleConfig()
        style_cfg.set_species_color("Берёза повислая", "#ff0055")
        style_cfg.set_species_label("Берёза повислая", "Бп")
        style_cfg.size_by_diameter = True
        assert style_cfg.get_species_color("береза повислая") == "#ff0055"
        assert style_cfg.get_species_color("") == EMPTY_VALUE_COLOR
        assert style_cfg.get_diameter_color(0.0) == EMPTY_VALUE_COLOR
        assert style_cfg.get_diameter_color(10.0) == DEFAULT_DIAMETER_BINS[0]["color"]
        assert style_cfg.get_diameter_color(10.1) == DEFAULT_DIAMETER_BINS[1]["color"]
        assert style_cfg.get_diameter_color(80.0) == DEFAULT_DIAMETER_BINS[-1]["color"]

        win.load_project(bm_proj)
        app.processEvents()
        win.action_toggle_minimap()
        mm = win.minimap_window
        assert len(mm._project_basemaps) == 2
        mm.set_style_config(style_cfg)
        mm.add_custom_basemap(CustomBasemapEntry(
            id="xyz_test", kind="xyz", title="Тест XYZ",
            source="https://tile.example.org/{z}/{x}/{y}.png",
        ))
        mm.resize(780, 560)
        idx_sp = mm.combo_color_by.findData("species")
        idx_dm = mm.combo_color_by.findData("diameter")
        assert idx_sp >= 2 and idx_dm >= 3
        mm.combo_color_by.setCurrentIndex(idx_sp)
        mm.chk_labels.setChecked(True)
        mm.combo_label_mode.setCurrentIndex(mm.combo_label_mode.findData("species"))
        mm.repaint()
        app.processEvents()
        # В одной точке -> антиперекрытие рисует выбранный объект ('Бп'), а второй перекрывающийся отсекается
        drawn_texts = [t for t, _r in mm.canvas.last_drawn_labels]
        assert "Бп" in drawn_texts
        assert len(mm.canvas.last_drawn_labels) < 2, "Overlapping badge should be skipped"

        # Проверка живого обновления цвета/диаметра при правке в инспекторе
        win.insp_species.setCurrentText("Липа мелколистная")
        win.insp_diam.setValue(48.0)
        app.processEvents()
        assert mm.canvas.points[0]["species"] == "Липа мелколистная"
        assert abs(mm.canvas.points[0]["diam_cm"] - 48.0) < 0.05

        # Проверка открытия диалогов стиля и своих подложек (тёмная и светлая тема)
        dlg_s = MapStyleDialog(mm.style_config, ["Берёза повислая"], initial_tab=0, is_dark=False, parent=mm)
        assert dlg_s.table_species.rowCount() > 0
        dlg_b = CustomBasemapsDialog(mm._all_custom_basemaps(), bm_proj, dm_bm.crs, is_dark=True, parent=mm)
        assert dlg_b.table.rowCount() == 3

        # Сохранение/восстановление настроек карты + сброс закадровой геометрии
        mm_ini = sec32_dir / "minimap_test.ini"
        mm_set = QtCore.QSettings(str(mm_ini), QtCore.QSettings.Format.IniFormat)
        mm.combo_color_by.setCurrentIndex(idx_dm)
        mm.combo_label_mode.setCurrentIndex(mm.combo_label_mode.findData("species_diam"))
        mm.move(99999, 99999)
        mm.save_settings(mm_set)
        mm_set.sync()
        mm.combo_color_by.setCurrentIndex(0)
        mm.restore_settings(mm_set)
        assert mm.combo_color_by.currentData() == "diameter"
        assert mm.combo_label_mode.currentData() == "species_diam"
        assert mm.style_config.species_labels.get("береза повислая") == "Бп"
        screens_now = QtGui.QGuiApplication.screens()
        if screens_now:
            assert any(s.availableGeometry().intersects(mm.frameGeometry()) for s in screens_now)

        # 32.6 Внешний GPKG с сохранением Diam_cm (включая запятую) и Height_m
        ext_gpkg = sec32_dir / "ext_diams.gpkg"
        gdf_ext = gpd_mod.GeoDataFrame(
            [{"FileName": "t_0001.las", "Species": "Дуб", "Diam_cm": "33,5", "Height_m": 18.2, "Status": "Хорошее"}],
            geometry=[ShpPoint(30.30, 59.95)],
            crs="EPSG:4326",
        )
        gdf_ext.to_file(ext_gpkg, driver="GPKG", layer="Tree")
        ext_pts = load_external_gpkg_points(ext_gpkg, ["t", "b", "p"])
        assert len(ext_pts) == 1 and abs(ext_pts[0]["diam_cm"] - 33.5) < 0.05 and abs(ext_pts[0]["height_m"] - 18.2) < 0.05

        # 32.7 Битый кэш фрагмента карты (HTML вместо PNG) удаляется автоматически
        tm_corrupt = TileManager(cache_root=sec32_dir / "tile_cache_corrupt")
        bad_tile = tm_corrupt._tile_file_path("osm", 10, 5, 7)
        bad_tile.parent.mkdir(parents=True, exist_ok=True)
        bad_tile.write_text("<html>502 Bad Gateway</html>", encoding="utf-8")
        assert tm_corrupt.get_tile("osm", 10, 5, 7) is None
        assert not bad_tile.exists(), "Corrupt cached tile must be unlinked"
        tm_corrupt.shutdown()

        # 32.8 Пустой проект очищает точки на уже открытой карте (без показа модального окна)
        empty_proj = sec32_dir / "empty_proj"
        empty_proj.mkdir(parents=True, exist_ok=True)
        if win.table_model:
            win.table_model.is_dirty = False
        orig_warn_32 = QtWidgets.QMessageBox.warning
        QtWidgets.QMessageBox.warning = staticmethod(lambda *a, **kw: QtWidgets.QMessageBox.StandardButton.Ok)
        try:
            win.load_project(empty_proj)
            app.processEvents()
        finally:
            QtWidgets.QMessageBox.warning = orig_warn_32
        assert len(mm.canvas.points) == 0
        mm.hide()
        mm.canvas.close_resources()

        # 32.9 Скрытые сценарии scene_cloud_index: поздний 16-бит RGB, без RGB/интенсивности, отмена, усечённый файл, очистка v1
        late16_las = sec32_dir / "late16_scene.laz"
        hdr16 = laspy.LasHeader(point_format=3, version="1.2")
        hdr16.offsets = np.array([0.0, 0.0, 0.0])
        hdr16.scales = np.array([0.01, 0.01, 0.01])
        las16 = laspy.LasData(hdr16)
        las16.x = np.linspace(0.0, 2.0, 100)
        las16.y = np.linspace(0.0, 2.0, 100)
        las16.z = np.linspace(0.0, 10.0, 100)
        r16 = np.concatenate([np.full(50, 200, dtype=np.uint16), np.full(50, 65280, dtype=np.uint16)])
        las16.red = r16
        las16.green = r16
        las16.blue = r16
        las16.intensity = np.full(100, 1000, dtype=np.uint16)
        las16.write(str(late16_las))

        idx16_dir = build_scene_index(late16_las, cache_root=sec32_dir / "sc_cache", chunk_size=50)
        assert idx16_dir is not None
        sc16 = SceneCloudIndex(idx16_dir)
        q_pts, q_rgb, q_int = sc16.query_cylinder_with_attrs(1.0, 1.0, 0.0, 5.0, include_attrs=True)
        assert len(q_pts) == 100 and q_rgb is not None
        # Первые 50 точек (200 >> 8 == 0) и последние 50 точек (65280 >> 8 == 255)
        assert int(np.min(q_rgb[:, 0])) == 0 and int(np.max(q_rgb[:, 0])) == 255
        sc16.close()

        # Отмена построения индекса оставляет чистый каталог без ready.flag и .tmp
        cancel_ev = _threading.Event()
        cancel_ev.set()
        res_cancel = build_scene_index(late16_las, cache_root=sec32_dir / "sc_cancel", cancel_event=cancel_ev)
        assert res_cancel is None
        assert not any((sec32_dir / "sc_cancel").rglob("ready.flag"))
        assert not any((sec32_dir / "sc_cancel").rglob("*.tmp*"))

        # Очистка устаревших v1 индексов
        cl_root = sec32_dir / "sc_cleanup"
        (cl_root / "old_v1").mkdir(parents=True, exist_ok=True)
        (cl_root / "old_v1" / "ready.flag").write_text("v1:100:1\n", encoding="utf-8")
        (cl_root / "cur_v2").mkdir(parents=True, exist_ok=True)
        (cl_root / "cur_v2" / "ready.flag").write_text("v2:100:1\n", encoding="utf-8")
        assert cleanup_old_format_indexes(cl_root) == 1
        assert not (cl_root / "old_v1").exists() and (cl_root / "cur_v2").is_dir()

        # Проверка усечённого points.bin -> ValueError
        trunc_dir = sec32_dir / "trunc_idx"
        shutil.copytree(idx16_dir, trunc_dir)
        (trunc_dir / "points.bin").write_bytes(b"\x00" * 4)
        trunc_raised = False
        try:
            SceneCloudIndex(trunc_dir)
        except ValueError:
            trunc_raised = True
        assert trunc_raised, "Truncated points.bin must raise ValueError"

        # Облако сцены без RGB и без Intensity: режимы rgb и intensity откатываются на контрастный цвет без сбоя
        plain_proj = sec32_dir / "plain_scene_proj"
        plain_proj.mkdir(parents=True, exist_ok=True)
        hdr0 = laspy.LasHeader(point_format=0, version="1.2")
        hdr0.offsets = np.array([0.0, 0.0, 0.0])
        hdr0.scales = np.array([0.01, 0.01, 0.01])
        las0 = laspy.LasData(hdr0)
        las0.x = np.linspace(0.0, 5.0, 60)
        las0.y = np.linspace(0.0, 5.0, 60)
        las0.z = np.linspace(0.0, 8.0, 60)
        las0.write(str(plain_proj / "scene_plain.las"))
        create_mock_tree_las(plain_proj / "t" / "t_0001.las", center_x=2.5, center_y=2.5, z_base=0.0)
        pd.DataFrame([{
            "FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Ель",
            "Diam_cm": 20.0, "Height_m": 10.0, "Crown_Area_m2": 3.0, "Status": "Хорошее",
        }]).to_csv(plain_proj / "plain_Tree_WGS.csv", index=False, encoding="utf-8-sig")

        win.load_project(plain_proj)
        app.processEvents()
        # Сбрасываем возможный срез с предыдущей секции
        idx_none_slice = pcv.combo_slice_mode.findData("none")
        if idx_none_slice >= 0:
            pcv.combo_slice_mode.setCurrentIndex(idx_none_slice)
        # Подключаем локальный кэш индекса
        idx0_dir = build_scene_index(plain_proj / "scene_plain.las", cache_root=sec32_dir / "sc_plain_cache")
        assert idx0_dir is not None
        pcv.set_scene_cloud(plain_proj / "scene_plain.las", cache_root=sec32_dir / "sc_plain_cache")
        pcv.btn_scene_overlay.setChecked(True)
        pcv.set_scene_overlay_color_mode("rgb")
        app.processEvents()
        assert "scene_overlay" in pcv.plotter.actors
        assert "нет RGB" in pcv.lbl_scene_info.text()

        # В формате LAS 0 intensity присутствует всегда; имитируем индекс без файла intensity.bin
        pcv.shutdown_scene_index()
        (idx0_dir / "intensity.bin").unlink(missing_ok=True)
        pcv.set_scene_cloud(plain_proj / "scene_plain.las", cache_root=sec32_dir / "sc_plain_cache")
        pcv.set_scene_overlay_color_mode("intensity")
        app.processEvents()
        assert "scene_overlay" in pcv.plotter.actors
        assert "нет инт." in pcv.lbl_scene_info.text()

        pcv.btn_scene_overlay.setChecked(False)
        pcv.shutdown_scene_index()
        shutil.rmtree(get_scene_index_dir(plain_proj / "scene_plain.las"), ignore_errors=True)

        # Круговой тест переноса в 'Часть (p/)' с camera_meta.json, сохранением (.bak) и проверкой валидатора (0 ошибок)
        p_rt_dir = sec32_dir / "part_roundtrip"
        create_mock_tree_las(p_rt_dir / "t" / "t_0001.las")
        (p_rt_dir / "photos").mkdir(parents=True, exist_ok=True)
        _PilImg.fromarray(np.full((16, 16, 3), 180, dtype=np.uint8)).save(p_rt_dir / "photos" / "t_0001_001.jpg")
        (p_rt_dir / "camera_meta.json").write_text(
            json.dumps({"photos/t_0001_001.jpg": {"yaw": 0.0, "t": [0, 0, 0]}}, ensure_ascii=False),
            encoding="utf-8",
        )
        df_prt = pd.DataFrame([{
            "FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Сосна",
            "Diam_cm": 18.0, "Height_m": 12.0, "Crown_Area_m2": 4.0, "Status": "Хорошее",
            "Lat": 59.95, "Lon": 30.30,
        }])
        df_prt.to_csv(p_rt_dir / "prt_Tree_WGS.csv", index=False, encoding="utf-8-sig")
        dm_prt = ProjectDataManager(p_rt_dir)
        ok_mv, msg_mv = dm_prt.change_object_class(0, "p")
        assert ok_mv, f"Part move failed: {msg_mv}"
        ok_sv, msg_sv = dm_prt.save_changes(dm_prt.df)
        assert ok_sv, f"Part save failed: {msg_sv}"
        assert (p_rt_dir / "p" / "p_0001.las").is_file()
        assert (p_rt_dir / "photos" / "p" / "p_0001.jpg").is_file()
        assert (p_rt_dir / "prt_Tree_WGS.csv.bak").is_file()
        assert (p_rt_dir / "camera_meta.json.bak").is_file()
        meta_reloaded = json.loads((p_rt_dir / "camera_meta.json").read_text(encoding="utf-8"))
        assert "photos/p/p_0001.jpg" in meta_reloaded
        dm_prt2 = ProjectDataManager(p_rt_dir)
        rep_prt = validate_project(dm_prt2)
        assert rep_prt["summary"]["errors"] == 0, f"Unexpected errors after part roundtrip: {rep_prt['issues']}"

        print("[Pass] Section 32 Custom Basemaps, Species/Diameter Styles & Hidden Edge Cases verified.")

        # --- Section 33: Merging Parts from p/ & Startup Cache Cleanup ---
        print("\n--- Testing Section 33: Merging Parts from p/ ---")
        from attribute_model import merge_las_files
        from merge_parts_dialog import MergePartsDialog

        sec33_dir = test_dir / "sec33_merge_parts"
        sec33_dir.mkdir(parents=True, exist_ok=True)

        # 33.1 merge_las_files с разными offsets/scales, RGB и intensity
        las_a = sec33_dir / "diff_a.las"
        hdr_a = laspy.LasHeader(point_format=3, version="1.2")
        hdr_a.offsets = np.array([100.0, 200.0, 10.0])
        hdr_a.scales = np.array([0.001, 0.001, 0.001])
        da = laspy.LasData(hdr_a)
        da.x = np.array([100.5, 101.0], dtype=np.float64)
        da.y = np.array([200.5, 201.0], dtype=np.float64)
        da.z = np.array([10.0, 15.0], dtype=np.float64)
        da.red = np.array([1000, 2000], dtype=np.uint16)
        da.green = np.array([3000, 4000], dtype=np.uint16)
        da.blue = np.array([5000, 6000], dtype=np.uint16)
        da.intensity = np.array([11, 22], dtype=np.uint16)
        da.write(str(las_a))

        las_b = sec33_dir / "diff_b.las"
        hdr_b = laspy.LasHeader(point_format=3, version="1.2")
        hdr_b.offsets = np.array([500.0, 600.0, 50.0])
        hdr_b.scales = np.array([0.01, 0.01, 0.01])
        db = laspy.LasData(hdr_b)
        db.x = np.array([102.0, 103.5], dtype=np.float64)
        db.y = np.array([202.0, 203.5], dtype=np.float64)
        db.z = np.array([25.0, 30.0], dtype=np.float64)
        db.red = np.array([7000, 8000], dtype=np.uint16)
        db.green = np.array([9000, 10000], dtype=np.uint16)
        db.blue = np.array([11000, 12000], dtype=np.uint16)
        db.intensity = np.array([33, 44], dtype=np.uint16)
        db.write(str(las_b))

        merged_diff = sec33_dir / "merged_diff.las"
        n_merged_diff = merge_las_files([las_a, las_b], merged_diff)
        assert n_merged_diff == 4
        md = laspy.read(str(merged_diff))
        assert len(md.x) == 4
        assert abs(float(md.x[0]) - 100.5) < 0.01 and abs(float(md.x[3]) - 103.5) < 0.01
        assert abs(float(md.z[3]) - 30.0) < 0.01
        assert list(md.intensity) == [11, 22, 33, 44]
        assert list(md.red) == [1000, 2000, 7000, 8000]

        # Проверка merge_las_files на реальных файлах LAS 1.4 fmt 7 с extra_dimension (treeID)
        erm_t1 = Path(r"C:\Vision\Project\2026-11-16_Build_6_ERM_Crop_segm\t\t_0001.las")
        erm_t2 = Path(r"C:\Vision\Project\2026-11-16_Build_6_ERM_Crop_segm\t\t_0002.las")
        if erm_t1.is_file() and erm_t2.is_file():
            erm_merged = sec33_dir / "erm_merged.laz"
            n_erm_1 = laspy.read(str(erm_t1)).header.point_count
            n_erm_2 = laspy.read(str(erm_t2)).header.point_count
            n_erm_tot = merge_las_files([erm_t1, erm_t2], erm_merged)
            assert n_erm_tot == n_erm_1 + n_erm_2
            rm_erm = laspy.read(str(erm_merged))
            assert "treeID" in rm_erm.point_format.dimension_names
            assert len(rm_erm.x) == n_erm_tot

        # 33.2 Круговой тест объединения частей p_0001 + p_0002 -> t_0002
        mp_proj = sec33_dir / "merge_proj"
        create_mock_tree_las(mp_proj / "t" / "t_0001.las", center_x=10.0, center_y=10.0, z_base=0.0, height=11.0)
        create_mock_tree_las(mp_proj / "p" / "p_0001.las", center_x=20.0, center_y=20.0, z_base=0.0, height=8.0)
        create_mock_tree_las(mp_proj / "p" / "p_0002.las", center_x=21.2, center_y=20.5, z_base=7.0, height=9.0)
        create_mock_tree_las(mp_proj / "p" / "p_0003.las", center_x=60.0, center_y=60.0, z_base=0.0, height=6.0)

        (mp_proj / "photos" / "t").mkdir(parents=True, exist_ok=True)
        (mp_proj / "photos" / "p").mkdir(parents=True, exist_ok=True)
        _PilImg.fromarray(np.full((24, 24, 3), 100, dtype=np.uint8)).save(mp_proj / "photos" / "t" / "t_0001.jpg")
        _PilImg.fromarray(np.full((24, 24, 3), 140, dtype=np.uint8)).save(mp_proj / "photos" / "p" / "p_0001.jpg")
        _PilImg.fromarray(np.full((24, 24, 3), 180, dtype=np.uint8)).save(mp_proj / "photos" / "p" / "p_0002.jpg")
        _PilImg.fromarray(np.full((24, 24, 3), 220, dtype=np.uint8)).save(mp_proj / "photos" / "p" / "p_0003.jpg")
        (mp_proj / "camera_meta.json").write_text(
            json.dumps({
                "photos/t/t_0001.jpg": {"yaw": 0.1, "t": [10, 10, 0]},
                "photos/p/p_0001.jpg": {"yaw": 0.2, "t": [20, 20, 0]},
                "photos/p/p_0002.jpg": {"yaw": 0.3, "t": [21, 20, 0]},
                "photos/p/p_0003.jpg": {"yaw": 0.4, "t": [60, 60, 0]},
            }, ensure_ascii=False),
            encoding="utf-8",
        )

        df_mp = pd.DataFrame([
            {
                "FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Сосна обыкновенная",
                "Diam_cm": 22.0, "Height_m": 11.0, "Crown_Area_m2": 3.0, "Status": "Хорошее",
                "Comment": "Стоит", "Lat": 59.95, "Lon": 30.30,
            },
            {
                "FileName": "p_0001.las", "LifeForm": "Часть", "Species": "",
                "Diam_cm": 0.0, "Height_m": 8.0, "Crown_Area_m2": 2.0, "Status": "Хорошее",
                "Comment": "Нижняя часть", "Lat": 59.951, "Lon": 30.301,
            },
            {
                "FileName": "p_0002.las", "LifeForm": "Часть", "Species": "Берёза повислая",
                "Diam_cm": 28.5, "Height_m": 9.0, "Crown_Area_m2": 2.0, "Status": "Хорошее",
                "Comment": "Крона сверху", "Lat": 59.9511, "Lon": 30.3011,
            },
            {
                "FileName": "p_0003.las", "LifeForm": "Часть", "Species": "Липа мелколистная",
                "Diam_cm": 16.0, "Height_m": 6.0, "Crown_Area_m2": 1.5, "Status": "Хорошее",
                "Comment": "Отдельная", "Lat": 59.952, "Lon": 30.302,
            },
        ])
        gdf_mp = gpd_mod.GeoDataFrame(
            df_mp,
            geometry=[ShpPoint(r["Lon"], r["Lat"]) for _, r in df_mp.iterrows()],
            crs="EPSG:4326",
        )
        gdf_mp.to_file(mp_proj / "mp_Tree_WGS.gpkg", driver="GPKG", layer="Tree")
        df_mp.to_csv(mp_proj / "mp_Tree_WGS.csv", index=False, encoding="utf-8-sig")

        dm_mp = ProjectDataManager(mp_proj)
        # Проверка отклонений некорректных вызовов
        assert dm_mp.merge_parts([1], target_class="t")[0] is False
        assert dm_mp.merge_parts([0, 1], target_class="t")[0] is False  # t_0001 не из p/
        assert dm_mp.merge_parts([1, 2], target_class="t", primary_row=3)[0] is False

        # Диалог выбора частей + предпросмотр + предупреждение > 15 м
        dlg_mp = MergePartsDialog(dm_mp, dm_mp.df, initial_primary_row=1, is_dark=True)
        assert dlg_mp.table.rowCount() == 3
        assert dlg_mp.btn_merge.isEnabled() is False  # изначально выбрана 1 основная часть
        dlg_mp.spin_near_radius.setValue(5.0)
        dlg_mp._on_select_nearby()
        params_near = dlg_mp.get_merge_params()
        assert set(params_near["row_indices"]) == {1, 2}, f"Expected nearby parts 1 & 2, got {params_near}"
        assert dlg_mp.btn_merge.isEnabled() is True
        assert dlg_mp.lbl_warning.isHidden() is True
        dlg_mp.preview_canvas.repaint()
        dlg_mp.preview_canvas.mousePressEvent(QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonPress, QtCore.QPointF(150, 100), QtCore.QPointF(150, 100),
            QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier,
        ))
        dlg_mp.preview_canvas.mouseMoveEvent(QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseMove, QtCore.QPointF(210, 115), QtCore.QPointF(210, 115),
            QtCore.Qt.MouseButton.NoButton, QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.KeyboardModifier.NoModifier,
        ))
        dlg_mp.preview_canvas.mouseReleaseEvent(QtGui.QMouseEvent(
            QtCore.QEvent.Type.MouseButtonRelease, QtCore.QPointF(210, 115), QtCore.QPointF(210, 115),
            QtCore.Qt.MouseButton.LeftButton, QtCore.Qt.MouseButton.NoButton, QtCore.Qt.KeyboardModifier.NoModifier,
        ))
        # Проверка предупреждения при включении далёкой части p_0003 (~56 м)
        dlg_mp.spin_near_radius.setValue(50.0)
        dlg_mp.table.item(2, 0).setCheckState(QtCore.Qt.CheckState.Checked)
        assert dlg_mp.lbl_warning.isHidden() is False
        dlg_mp.close()

        # Проверка светлой темы диалога
        dlg_mp_light = MergePartsDialog(dm_mp, dm_mp.df, initial_primary_row=1, is_dark=False)
        dlg_mp_light.preview_canvas.repaint()
        dlg_mp_light.close()

        # Реальное объединение через GUI-проект win (видимость кнопки btn_merge_parts_action)
        win.load_project(mp_proj)
        app.processEvents()
        assert win.btn_merge_parts_action.isVisible() is True
        assert win.act_merge_parts.isEnabled() is True

        ok_m, msg_m, res_fn = dm_mp.merge_parts(
            row_indices=[1, 2],
            target_class="t",
            primary_row=1,
            keep_all_photos=True,
        )
        assert ok_m, f"merge_parts failed: {msg_m}"
        assert res_fn == "t_0002.las", f"Expected t_0002.las, got {res_fn}"
        assert (mp_proj / "t" / "t_0002.las").is_file()
        assert (mp_proj / "p" / "p_0001.las").is_file()
        assert not (mp_proj / "p" / "p_0002.las").exists()
        assert not (mp_proj / "p" / "p_0003.las").exists()
        merged_t2 = laspy.read(str(mp_proj / "t" / "t_0002.las"))
        assert len(merged_t2.x) == 600
        row_t2 = dm_mp.df[dm_mp.df["FileName"] == "t_0002.las"].iloc[0]
        assert row_t2["Species"] == "Берёза повислая"
        assert abs(float(row_t2["Diam_cm"]) - 28.5) < 0.05
        assert abs(float(row_t2["Height_m"]) - 16.0) < 0.2
        assert "Нижняя часть" in row_t2["Comment"] and "Крона сверху" in row_t2["Comment"]
        assert (mp_proj / "photos" / "t" / "t_0002_1.jpg").is_file()
        assert (mp_proj / "photos" / "t" / "t_0002_2.jpg").is_file()
        meta_after_m = json.loads((mp_proj / "camera_meta.json").read_text(encoding="utf-8"))
        assert "photos/t/t_0002_1.jpg" in meta_after_m and "photos/t/t_0002_2.jpg" in meta_after_m
        assert "photos/p/p_0001.jpg" in meta_after_m  # бывшая p_0003 перенумерована в p_0001
        assert any(d.is_dir() and d.name.startswith(".vision_merged_backup_") for d in mp_proj.iterdir())

        # Проверка валидатора после перезагрузки проекта (0 ошибок, 0 неучтённых файлов)
        dm_mp_reloaded = ProjectDataManager(mp_proj)
        rep_mp = validate_project(dm_mp_reloaded)
        assert rep_mp["summary"]["errors"] == 0, f"Unexpected validation errors: {rep_mp['issues']}"
        assert not any("Неучтённый файл" in iss.message for iss in rep_mp["issues"])

        # После объединения осталась 1 часть в p/ -> кнопка объединения автоматически скрывается
        win.load_project(mp_proj)
        app.processEvents()
        assert win.btn_merge_parts_action.isVisible() is False
        assert win.act_merge_parts.isEnabled() is False

        # 33.3 Тест keep_all_photos=False + target_class='p' + формат .laz
        laz_proj = sec33_dir / "merge_laz_proj"
        create_mock_tree_las(laz_proj / "p" / "p_0001.laz", center_x=5.0, center_y=5.0, z_base=0.0, height=5.0)
        create_mock_tree_las(laz_proj / "p" / "p_0002.laz", center_x=6.0, center_y=5.5, z_base=4.0, height=5.0)
        (laz_proj / "photos" / "p").mkdir(parents=True, exist_ok=True)
        _PilImg.fromarray(np.full((16, 16, 3), 120, dtype=np.uint8)).save(laz_proj / "photos" / "p" / "p_0001.jpg")
        _PilImg.fromarray(np.full((16, 16, 3), 150, dtype=np.uint8)).save(laz_proj / "photos" / "p" / "p_0002.jpg")
        pd.DataFrame([
            {"FileName": "p_0001.laz", "LifeForm": "Часть", "Species": "Дуб", "Diam_cm": 30.0, "Height_m": 5.0, "Crown_Area_m2": 2.0, "Status": "Хорошее", "Lat": 59.9, "Lon": 30.3},
            {"FileName": "p_0002.laz", "LifeForm": "Часть", "Species": "", "Diam_cm": 0.0, "Height_m": 5.0, "Crown_Area_m2": 2.0, "Status": "Хорошее", "Lat": 59.9, "Lon": 30.3},
        ]).to_csv(laz_proj / "laz_Tree_WGS.csv", index=False, encoding="utf-8-sig")
        dm_laz = ProjectDataManager(laz_proj)
        ok_l, msg_l, fn_l = dm_laz.merge_parts([0, 1], target_class="p", primary_row=0, keep_all_photos=False)
        assert ok_l, f"LAZ keep_all_photos=False merge failed: {msg_l}"
        assert fn_l == "p_0001.laz" and (laz_proj / "p" / "p_0001.laz").is_file()
        assert len(dm_laz.df) == 1
        assert laspy.read(str(laz_proj / "p" / "p_0001.laz")).header.point_count == 600
        assert (laz_proj / "photos" / "p" / "p_0001.jpg").is_file()
        assert not (laz_proj / "photos" / "p" / "p_0002.jpg").exists()

        print("[Pass] Section 33 Merging Parts from p/ verified.")

        # --- Section 34: Services/ Best-Circle Folders (Auto_Pipeline_Lite Integration) ---
        print("\n--- Testing Section 34: Services/ Best-Circle Folders ---")
        from attribute_model import COLUMN_HEADERS_RU, SERVICE_RING_SPECS

        def _write_test_service_ring(out_p: Path, cx: float, cy: float, cz: float, radius_m: float, rgb8: tuple, tilt_deg: float = 12.0):
            out_p.parent.mkdir(parents=True, exist_ok=True)
            ang = np.linspace(0.0, 2.0 * np.pi, 180, endpoint=False)
            local_chunks = []
            rgb_chunks = []
            for r_cur, mult in ((radius_m - 0.01, 0.6), (radius_m, 1.0), (radius_m + 0.01, 0.6)):
                th = np.deg2rad(tilt_deg)
                x_l = r_cur * np.cos(ang)
                y_l = r_cur * np.sin(ang) * np.cos(th)
                z_l = r_cur * np.sin(ang) * np.sin(th)
                local_chunks.append(np.column_stack([cx + x_l, cy + y_l, cz + z_l]))
                c16 = np.array([int(rgb8[0] * mult) * 257, int(rgb8[1] * mult) * 257, int(rgb8[2] * mult) * 257], dtype=np.uint16)
                rgb_chunks.append(np.tile(c16, (len(ang), 1)))
            pts = np.vstack(local_chunks)
            cols = np.vstack(rgb_chunks)
            hdr = laspy.LasHeader(point_format=7, version="1.4")
            hdr.scales = [0.001, 0.001, 0.001]
            hdr.offsets = [cx, cy, cz]
            ld = laspy.LasData(hdr)
            ld.x, ld.y, ld.z = pts[:, 0], pts[:, 1], pts[:, 2]
            ld.red, ld.green, ld.blue = cols[:, 0], cols[:, 1], cols[:, 2]
            ld.write(str(out_p))

        # Verify Russian column headers for Auto_Pipeline_Lite SERVICE_COLUMNS
        assert COLUMN_HEADERS_RU["Slant_Angle_deg"] == "Угол наклона (°)"
        assert COLUMN_HEADERS_RU["Point_Quantity"] == "Точек (лучш.)"
        assert COLUMN_HEADERS_RU["Point_Quantity_Plus2cm"] == "Точек (+2 см)"
        assert COLUMN_HEADERS_RU["Point_Quantity_Plus4cm"] == "Точек (+4 см)"

        # Verify table-less project with Services/ creates NO fake rows
        svc_notable = test_dir / "svc_notable_proj"
        (svc_notable / "t").mkdir(parents=True, exist_ok=True)
        create_mock_tree_las(svc_notable / "t" / "t_0001.las", center_x=10.0, center_y=20.0, z_base=5.0, height=8.0)
        _write_test_service_ring(svc_notable / "Services" / "01_Best_Ring" / "t_0001_best.laz", 10.0, 20.0, 6.3, 0.12, (0, 255, 0))
        dm_notable = ProjectDataManager(svc_notable)
        assert len(dm_notable.df) == 1, f"Services/ rings leaked into table-less df: {list(dm_notable.df['FileName'])}"
        assert dm_notable.scene_cloud_path is None
        assert not any("services" in str(p).lower() for p in dm_notable.las_index.values())

        # Full project with Services/, CSV metrics, camera_meta.json, and p/ parts
        svc_proj = test_dir / "svc_proj"
        for sub in ("t", "b", "p", "photos/t", "photos/b", "photos/p"):
            (svc_proj / sub).mkdir(parents=True, exist_ok=True)
        create_mock_tree_las(svc_proj / "t" / "t_0001.las", center_x=100.0, center_y=200.0, z_base=10.0, height=12.0)
        create_mock_tree_las(svc_proj / "t" / "t_0002.las", center_x=110.0, center_y=200.0, z_base=10.0, height=10.0)
        create_mock_tree_las(svc_proj / "b" / "b_0001.las", center_x=105.0, center_y=205.0, z_base=10.0, height=2.0)
        create_mock_tree_las(svc_proj / "p" / "p_0001.las", center_x=120.0, center_y=200.0, z_base=10.0, height=6.0)
        create_mock_tree_las(svc_proj / "p" / "p_0002.las", center_x=121.0, center_y=200.5, z_base=10.0, height=6.0)
        _PilImg.fromarray(np.full((16, 16, 3), 140, dtype=np.uint8)).save(svc_proj / "photos" / "t" / "t_0001.jpg")
        _write_test_service_ring(svc_proj / "Services" / "01_Best_Ring" / "t_0001_best.laz", 100.0, 200.0, 11.3, 0.14, (0, 255, 0))
        _write_test_service_ring(svc_proj / "Services" / "02_Ring_Plus2cm" / "t_0001_plus2cm.laz", 100.0, 200.0, 11.3, 0.15, (255, 215, 0))
        _write_test_service_ring(svc_proj / "Services" / "03_Ring_Plus4cm" / "t_0001_plus4cm.laz", 100.0, 200.0, 11.3, 0.16, (255, 50, 50))
        _write_test_service_ring(svc_proj / "Services" / "01_Best_Ring" / "p_0002_best.laz", 121.0, 200.5, 11.3, 0.10, (0, 255, 0))

        (svc_proj / "camera_meta.json").write_text(
            json.dumps({"t/t_0001.las": {"photo": "photos/t/t_0001.jpg"}}, ensure_ascii=False),
            encoding="utf-8",
        )
        pd.DataFrame([
            {"FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Берёза", "Diam_cm": 28.0, "Height_m": 12.0, "Crown_Area_m2": 5.0, "Slant_Angle_deg": 4.2, "Point_Quantity": 48, "Point_Quantity_Plus2cm": 19, "Point_Quantity_Plus4cm": 7, "Status": "Хорошее", "Lat": 59.9, "Lon": 30.3},
            {"FileName": "t_0002.las", "LifeForm": "Дерево", "Species": "Сосна", "Diam_cm": 24.0, "Height_m": 10.0, "Crown_Area_m2": 4.0, "Slant_Angle_deg": 1.1, "Point_Quantity": 0, "Point_Quantity_Plus2cm": 0, "Point_Quantity_Plus4cm": 0, "Status": "Хорошее", "Lat": 59.9001, "Lon": 30.3},
            {"FileName": "b_0001.las", "LifeForm": "Кустарник", "Species": "", "Diam_cm": 0.0, "Height_m": 2.0, "Crown_Area_m2": 1.5, "Slant_Angle_deg": 0.0, "Point_Quantity": 0, "Point_Quantity_Plus2cm": 0, "Point_Quantity_Plus4cm": 0, "Status": "Хорошее", "Lat": 59.9002, "Lon": 30.3},
            {"FileName": "p_0001.las", "LifeForm": "Часть", "Species": "Ель", "Diam_cm": 20.0, "Height_m": 6.0, "Crown_Area_m2": 2.0, "Slant_Angle_deg": 0.0, "Point_Quantity": 0, "Point_Quantity_Plus2cm": 0, "Point_Quantity_Plus4cm": 0, "Status": "Хорошее", "Lat": 59.9003, "Lon": 30.3},
            {"FileName": "p_0002.las", "LifeForm": "Часть", "Species": "", "Diam_cm": 0.0, "Height_m": 6.0, "Crown_Area_m2": 2.0, "Slant_Angle_deg": 0.0, "Point_Quantity": 15, "Point_Quantity_Plus2cm": 0, "Point_Quantity_Plus4cm": 0, "Status": "Хорошее", "Lat": 59.9004, "Lon": 30.3},
        ]).to_csv(svc_proj / "svc_Tree_WGS.csv", index=False, encoding="utf-8-sig")

        dm_svc = ProjectDataManager(svc_proj)
        assert dm_svc.has_service_rings() is True
        assert dm_svc.services_dir == svc_proj / "Services"
        assert dm_svc.scene_cloud_path is None
        assert set(dm_svc.get_service_rings_for_stem("t_0001").keys()) == {"best", "plus2cm", "plus4cm"}
        assert not any("services" in str(p).lower() for p in dm_svc.las_index.values())

        # Validator must produce ZERO orphan warnings for Services/
        val_svc = validate_project(dm_svc)
        svc_orphans = [it for it in val_svc["issues"] if "services" in it.message.lower() or "best.laz" in it.filename.lower()]
        assert len(svc_orphans) == 0, f"Unexpected validator warnings for Services/: {svc_orphans}"

        # GUI integration: hidden without Services/, visible with Services/
        win.load_project(laz_proj)
        app.processEvents()
        assert win.point_cloud_view.scroll_services.isHidden() is True

        win.load_project(svc_proj)
        app.processEvents()
        pcv_svc = win.point_cloud_view
        pcv_svc.set_service_rings_prefs(enabled=True, best=True, plus2cm=False, plus4cm=False)
        win.table_view.selectRow(0)
        app.processEvents()
        assert pcv_svc.scroll_services.isHidden() is False
        assert "service_ring_best" in pcv_svc.plotter.actors
        assert "service_ring_plus2cm" not in pcv_svc.plotter.actors
        assert "service_ring_plus4cm" not in pcv_svc.plotter.actors
        info_txt = pcv_svc.lbl_service_rings_info.text()
        assert "D≈28.0 см" in info_txt and "48 / 19 / 7" in info_txt, f"Unexpected ring info: {info_txt}"

        # Toggle +2cm and +4cm layers
        pcv_svc.chk_ring_plus2cm.setChecked(True)
        pcv_svc.chk_ring_plus4cm.setChecked(True)
        app.processEvents()
        assert "service_ring_plus2cm" in pcv_svc.plotter.actors
        assert "service_ring_plus4cm" in pcv_svc.plotter.actors

        # Focus ring button switches to horizontal slice at ring Z (~1.30 m)
        pcv_svc._on_focus_service_ring_clicked()
        app.processEvents()
        assert pcv_svc.slice_mode == "horizontal"
        assert abs(pcv_svc.slice_pos - 1.30) < 0.08, f"Expected slice_pos ~1.30, got {pcv_svc.slice_pos}"
        # Rings must remain intact even while slicing
        assert "service_ring_best" in pcv_svc.plotter.actors

        # Eraser mode must not remove ring actors; saving & restoring .bak keeps rings
        pcv_svc._is_erasing = True
        pcv_svc._update_service_rings_overlay(render=False)
        pcv_svc._is_erasing = False
        assert "service_ring_best" in pcv_svc.plotter.actors
        pcv_svc.active_mask[:10] = False
        pcv_svc.raw_points = pcv_svc._orig_points[pcv_svc.active_mask]
        assert pcv_svc.save_cleaned_las(show_dialog=False) is True
        pcv_svc.restore_from_backup_las(show_dialog=False)
        app.processEvents()
        assert "service_ring_best" in pcv_svc.plotter.actors

        # QSettings round-trip persistence for service ring prefs
        s_ring = QtCore.QSettings(str(test_dir / "svc_ui_state.ini"), QtCore.QSettings.Format.IniFormat)
        pcv_svc.set_service_rings_prefs(enabled=False, best=True, plus2cm=True, plus4cm=False)
        win.save_ui_state(s_ring)
        pcv_svc.set_service_rings_prefs(enabled=True, best=False, plus2cm=False, plus4cm=True)
        win.restore_ui_state(s_ring)
        assert pcv_svc.service_rings_enabled is False
        assert pcv_svc.service_ring_layers == {"best": True, "plus2cm": True, "plus4cm": False}

        # Reclassify t_0001 -> b -> t and verify Services/ rings move cleanly & camera_meta is clean
        ok_m1, msg_m1 = dm_svc.change_object_class(0, "b")
        assert ok_m1, f"Move t_0001->b failed: {msg_m1}"
        new_b_stem = Path(dm_svc.last_renumber_row_names[0]).stem
        for spec in SERVICE_RING_SPECS:
            assert (svc_proj / "Services" / spec["subdir"] / f"{new_b_stem}_{spec['suffix']}.laz").is_file()
            assert not (svc_proj / "Services" / spec["subdir"] / f"t_0001_{spec['suffix']}.laz").exists()
        cam_txt = (svc_proj / "camera_meta.json").read_text(encoding="utf-8")
        assert "services" not in cam_txt.lower(), f"camera_meta polluted with Services/: {cam_txt}"

        ok_m2, msg_m2 = dm_svc.change_object_class(0, "t")
        assert ok_m2, f"Move b->t failed: {msg_m2}"
        restored_t_stem = Path(dm_svc.last_renumber_row_names[0]).stem
        for spec in SERVICE_RING_SPECS:
            assert (svc_proj / "Services" / spec["subdir"] / f"{restored_t_stem}_{spec['suffix']}.laz").is_file()

        # merge_parts() backs up secondary part's Services/ ring and removes it from Services/
        p_rows_svc = [i for i in range(len(dm_svc.df)) if dm_svc.get_class_of_row(i) == "p"]
        assert len(p_rows_svc) == 2
        ok_mp, msg_mp, _fn_mp = dm_svc.merge_parts(p_rows_svc, target_class="t", primary_row=p_rows_svc[0])
        assert ok_mp, f"merge_parts with Services/ failed: {msg_mp}"
        assert not (svc_proj / "Services" / "01_Best_Ring" / "p_0002_best.laz").exists()
        bkp_hits = list(svc_proj.glob(".vision_merged_backup_*/Services/01_Best_Ring/p_0002_best.laz"))
        assert len(bkp_hits) == 1, f"Expected backed-up secondary service ring, got {bkp_hits}"

        print("[Pass] Section 34 Services/ Best-Circle Folders verified.")

        # ------------------------------------------------------------------
        # Section 35: Reversible Undo for merge_parts (data + files + GUI)
        # ------------------------------------------------------------------
        print("\n--- Section 35: Testing Merge Parts Undo ---")
        import json
        undo_proj = test_dir / "merge_undo_proj"
        for sub in (
            "t", "b", "p", "photos/t", "photos/p", "photos/mask/p",
            "Services/01_Best_Ring", "Services/02_Ring_Plus2cm", "Services/03_Ring_Plus4cm",
        ):
            (undo_proj / sub).mkdir(parents=True, exist_ok=True)

        def _write_test_las(path_obj: Path, count: int, x0: float, y0: float, z0: float):
            hdr = laspy.LasHeader(point_format=3, version="1.2")
            hdr.scales = np.array([0.001, 0.001, 0.001])
            hdr.offsets = np.array([0.0, 0.0, 0.0])
            las_o = laspy.LasData(hdr)
            xs = np.linspace(x0, x0 + 0.5, count)
            ys = np.linspace(y0, y0 + 0.5, count)
            zs = np.linspace(z0, z0 + 2.0, count)
            las_o.x = xs
            las_o.y = ys
            las_o.z = zs
            las_o.write(str(path_obj))

        _write_test_las(undo_proj / "t" / "t_0001.las", 40, 0.0, 0.0, 0.0)
        _write_test_las(undo_proj / "p" / "p_0001.las", 30, 1.0, 1.0, 0.0)
        _write_test_las(undo_proj / "p" / "p_0002.las", 50, 1.2, 1.1, 2.0)
        _write_test_las(undo_proj / "p" / "p_0003.las", 60, 5.0, 5.0, 0.0)
        _write_test_las(undo_proj / "p" / "p_0004.las", 70, 5.1, 5.2, 1.5)

        for spec in SERVICE_RING_SPECS:
            _write_test_las(undo_proj / "Services" / spec["subdir"] / f"p_0002_{spec['suffix']}.laz", 10, 1.2, 1.1, 1.3)
            _write_test_las(undo_proj / "Services" / spec["subdir"] / f"p_0003_{spec['suffix']}.laz", 12, 5.0, 5.0, 1.3)

        (undo_proj / "photos" / "t" / "t_0001.jpg").write_bytes(b"img_t1")
        (undo_proj / "photos" / "p" / "p_0001.jpg").write_bytes(b"img_p1")
        (undo_proj / "photos" / "p" / "p_0002.jpg").write_bytes(b"img_p2")
        (undo_proj / "photos" / "p" / "p_0003.jpg").write_bytes(b"img_p3")
        (undo_proj / "photos" / "p" / "p_0004.jpg").write_bytes(b"img_p4")
        (undo_proj / "photos" / "mask" / "p" / "p_0002_mask.png").write_bytes(b"mask_p2")
        (undo_proj / "photos" / "mask" / "p" / "p_0003_mask.png").write_bytes(b"mask_p3")

        orig_cam_meta = {
            "photos/p/p_0001.jpg": {"image_name": "p_0001.jpg", "las_file": "p/p_0001.las"},
            "photos/p/p_0002.jpg": {"image_name": "p_0002.jpg", "las_file": "p/p_0002.las"},
            "photos/p/p_0003.jpg": {"image_name": "p_0003.jpg", "las_file": "p/p_0003.las"},
            "photos/p/p_0004.jpg": {"image_name": "p_0004.jpg", "las_file": "p/p_0004.las"},
        }
        (undo_proj / "camera_meta.json").write_text(json.dumps(orig_cam_meta, indent=2, ensure_ascii=False), encoding="utf-8")

        undo_rows = [
            {"FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Сосна", "Diam_cm": 30.0, "Height_m": 10.0, "Crown_Area_m2": 12.0, "Status": "Хорошее", "Habitus": "", "Crown_Defects": "", "Stem_Defects": "", "Comment": "", "X": 0.2, "Y": 0.2, "Lat": 60.01, "Lon": 30.25, "photos": "photos/t/t_0001.jpg"},
            {"FileName": "p_0001.las", "LifeForm": "Часть", "Species": "Берёза", "Diam_cm": 22.0, "Height_m": 2.0, "Crown_Area_m2": 2.0, "Status": "Хорошее", "Habitus": "", "Crown_Defects": "", "Stem_Defects": "", "Comment": "низ", "X": 1.2, "Y": 1.2, "Lat": 60.011, "Lon": 30.251, "photos": "photos/p/p_0001.jpg"},
            {"FileName": "p_0002.las", "LifeForm": "Часть", "Species": "", "Diam_cm": 0.0, "Height_m": 2.0, "Crown_Area_m2": 3.0, "Status": "Хорошее", "Habitus": "", "Crown_Defects": "", "Stem_Defects": "", "Comment": "крона", "X": 1.4, "Y": 1.3, "Lat": 60.011, "Lon": 30.251, "photos": "photos/p/p_0002.jpg"},
            {"FileName": "p_0003.las", "LifeForm": "Часть", "Species": "Клён", "Diam_cm": 18.0, "Height_m": 2.0, "Crown_Area_m2": 2.5, "Status": "Хорошее", "Habitus": "", "Crown_Defects": "", "Stem_Defects": "", "Comment": "A", "X": 5.2, "Y": 5.2, "Lat": 60.012, "Lon": 30.252, "photos": "photos/p/p_0003.jpg"},
            {"FileName": "p_0004.las", "LifeForm": "Часть", "Species": "", "Diam_cm": 0.0, "Height_m": 2.0, "Crown_Area_m2": 2.5, "Status": "Хорошее", "Habitus": "", "Crown_Defects": "", "Stem_Defects": "", "Comment": "B", "X": 5.3, "Y": 5.4, "Lat": 60.012, "Lon": 30.252, "photos": "photos/p/p_0004.jpg"},
        ]
        pd.DataFrame(undo_rows).to_csv(undo_proj / "merge_undo_proj_Tree_WGS.csv", index=False, encoding="utf-8-sig")
        try:
            import openpyxl as _openpyxl_u
            if _openpyxl_u is not None:
                pd.DataFrame(undo_rows).to_excel(undo_proj / "merge_undo_proj_Tree_WGS.xlsx", index=False)
        except ImportError:
            pass

        dm_u = ProjectDataManager(undo_proj)
        assert not dm_u.can_undo_merge()
        orig_df_snapshot = dm_u.df.drop(columns=["geometry"], errors="ignore").copy()

        # 35.1 Merge p_0001 + p_0002 -> t (with p_0003/p_0004 renumbered), then undo completely
        ok_u1, msg_u1, res_u1 = dm_u.merge_parts([1, 2], target_class="t", primary_row=1, keep_all_photos=True)
        assert ok_u1 and res_u1 == "t_0002.las", f"merge #1 failed: {ok_u1}, {msg_u1}, {res_u1}"
        assert "отменить" in msg_u1.lower()
        assert dm_u.can_undo_merge()
        assert len(dm_u.df) == 4
        assert (undo_proj / "p" / "p_0001.las").is_file()  # was p_0003
        assert not (undo_proj / "p" / "p_0003.las").exists()
        assert not (undo_proj / "Services" / "01_Best_Ring" / "p_0002_best.laz").exists()
        assert (undo_proj / "Services" / "01_Best_Ring" / "p_0001_best.laz").is_file()
        assert len(list(undo_proj.glob(".vision_merged_backup_*"))) == 1

        ok_undo1, msg_undo1, rest_fns1 = dm_u.undo_last_merge()
        assert ok_undo1, f"undo #1 failed: {msg_undo1}"
        assert rest_fns1 == ["p_0001.las", "p_0002.las"]
        assert not dm_u.can_undo_merge()
        assert len(dm_u.df) == 5
        assert list(dm_u.df["FileName"]) == list(orig_df_snapshot["FileName"])
        assert len(laspy.read(str(undo_proj / "p" / "p_0001.las")).x) == 30
        assert len(laspy.read(str(undo_proj / "p" / "p_0002.las")).x) == 50
        assert len(laspy.read(str(undo_proj / "p" / "p_0003.las")).x) == 60
        assert len(laspy.read(str(undo_proj / "p" / "p_0004.las")).x) == 70
        for spec in SERVICE_RING_SPECS:
            assert (undo_proj / "Services" / spec["subdir"] / f"p_0002_{spec['suffix']}.laz").is_file()
            assert (undo_proj / "Services" / spec["subdir"] / f"p_0003_{spec['suffix']}.laz").is_file()
        assert (undo_proj / "photos" / "mask" / "p" / "p_0002_mask.png").read_bytes() == b"mask_p2"
        assert (undo_proj / "photos" / "mask" / "p" / "p_0003_mask.png").read_bytes() == b"mask_p3"
        cm_rest = json.loads((undo_proj / "camera_meta.json").read_text(encoding="utf-8"))
        assert cm_rest == orig_cam_meta, f"camera_meta mismatch: {cm_rest}"
        assert list(undo_proj.glob(".vision_merged_backup_*")) == [], "empty backup dir should be deleted"
        csv_rest = pd.read_csv(undo_proj / "merge_undo_proj_Tree_WGS.csv", encoding="utf-8-sig")
        assert list(csv_rest["FileName"]) == ["t_0001.las", "p_0001.las", "p_0002.las", "p_0003.las", "p_0004.las"]

        # 35.2 Merge with keep_all_photos=False -> undo restores discarded photo & mask
        ok_u2, msg_u2, _ = dm_u.merge_parts([1, 2], target_class="t", primary_row=1, keep_all_photos=False)
        assert ok_u2, msg_u2
        # p_0004 was renumbered to p_0002, so discarded img_p2/mask_p2 are only in backup
        assert (undo_proj / "photos" / "p" / "p_0002.jpg").read_bytes() == b"img_p4"
        assert not (undo_proj / "photos" / "mask" / "p" / "p_0002_mask.png").exists()
        ok_undo2, msg_undo2, _ = dm_u.undo_last_merge()
        assert ok_undo2, msg_undo2
        assert (undo_proj / "photos" / "p" / "p_0002.jpg").read_bytes() == b"img_p2"
        assert (undo_proj / "photos" / "p" / "p_0004.jpg").read_bytes() == b"img_p4"
        assert (undo_proj / "photos" / "mask" / "p" / "p_0002_mask.png").read_bytes() == b"mask_p2"

        # 35.3 Merge with target_class='p' (primary stays in p/)
        ok_u3, msg_u3, res_u3 = dm_u.merge_parts([1, 2], target_class="p", primary_row=1, keep_all_photos=True)
        assert ok_u3 and res_u3 == "p_0001.las", f"{ok_u3}, {msg_u3}, {res_u3}"
        assert len(laspy.read(str(undo_proj / "p" / "p_0001.las")).x) == 80
        ok_undo3, msg_undo3, _ = dm_u.undo_last_merge()
        assert ok_undo3, msg_undo3
        assert len(laspy.read(str(undo_proj / "p" / "p_0001.las")).x) == 30
        assert len(laspy.read(str(undo_proj / "p" / "p_0002.las")).x) == 50

        # 35.4 Multi-step LIFO undo (merge #1, merge #2 -> undo #2 -> undo #1)
        ok_m_a, msg_m_a, _ = dm_u.merge_parts([1, 2], target_class="t", primary_row=1)
        assert ok_m_a, msg_m_a
        p_after_a = [i for i in range(len(dm_u.df)) if dm_u.get_class_of_row(i) == "p"]
        assert len(p_after_a) == 2
        ok_m_b, msg_m_b, _ = dm_u.merge_parts(p_after_a, target_class="t", primary_row=p_after_a[0])
        assert ok_m_b, msg_m_b
        assert dm_u.peek_merge_undo_info()["stack_depth"] == 2
        assert len(dm_u.df) == 3

        ok_ub, msg_ub, _ = dm_u.undo_last_merge()
        assert ok_ub, msg_ub
        assert dm_u.peek_merge_undo_info()["stack_depth"] == 1
        assert len(dm_u.df) == 4
        assert len(laspy.read(str(undo_proj / "p" / "p_0001.las")).x) == 60
        assert len(laspy.read(str(undo_proj / "p" / "p_0002.las")).x) == 70

        ok_ua, msg_ua, _ = dm_u.undo_last_merge()
        assert ok_ua, msg_ua
        assert not dm_u.can_undo_merge()
        assert len(dm_u.df) == 5
        assert len(laspy.read(str(undo_proj / "p" / "p_0001.las")).x) == 30
        assert len(laspy.read(str(undo_proj / "p" / "p_0004.las")).x) == 70

        # 35.5 External renumber/change_class invalidates merge_undo_stack
        ok_mi, msg_mi, _ = dm_u.merge_parts([1, 2], target_class="t", primary_row=1)
        assert ok_mi and dm_u.can_undo_merge(), msg_mi
        ok_ext_ren, msg_ext_ren = dm_u.renumber_all_objects()
        assert ok_ext_ren, msg_ext_ren
        assert not dm_u.can_undo_merge(), "External renumber must clear merge_undo_stack"
        for bdir in undo_proj.glob(".vision_merged_backup_*"):
            shutil.rmtree(bdir, ignore_errors=True)

        # 35.6 GUI integration & Ctrl+Z priority (eraser undo before merge undo)
        win.load_project(undo_proj)
        app.processEvents()
        assert not win.btn_undo_merge_parts.isVisibleTo(win)
        assert not win.act_undo_merge_parts.isEnabled()

        p_gui_rows = [i for i in range(len(win.project_manager.df)) if win.project_manager.get_class_of_row(i) == "p"]
        assert len(p_gui_rows) == 2
        ok_mg, msg_mg, _ = win.project_manager.merge_parts(p_gui_rows, target_class="t", primary_row=p_gui_rows[0])
        assert ok_mg, msg_mg
        win.table_model.reload_dataframe(win.project_manager.df)
        win._update_merge_parts_button_visibility()
        app.processEvents()
        assert win.btn_undo_merge_parts_action.isVisible()
        assert win.act_undo_merge_parts.isEnabled()
        assert "t_0003.las" in win.btn_undo_merge_parts.toolTip()

        # Simulate active eraser undo stack on real loaded cloud: Ctrl+Z must undo eraser first and leave merge intact
        pcv_u = win.point_cloud_view
        assert pcv_u.active_mask is not None and len(pcv_u.active_mask) > 0
        orig_mask_backup = pcv_u.active_mask.copy()
        orig_undo_backup = list(pcv_u.eraser_undo_stack)
        orig_redo_backup = list(pcv_u.eraser_redo_stack)
        try:
            pcv_u.active_mask[0] = False
            pcv_u.eraser_undo_stack = [np.array([0], dtype=np.int64)]
            pcv_u.eraser_redo_stack = []
            win._action_global_undo()
            assert bool(pcv_u.active_mask[0]) is True, "Ctrl+Z should undo eraser stroke first"
            assert win.project_manager.can_undo_merge(), "Merge undo stack must stay intact when eraser undo ran"
        finally:
            pcv_u.active_mask = orig_mask_backup
            pcv_u.eraser_undo_stack = orig_undo_backup
            pcv_u.eraser_redo_stack = orig_redo_backup

        # Now eraser stack is empty -> action_undo_merge_parts rolls back cleanly
        assert win.action_undo_merge_parts(confirm=False) is True
        app.processEvents()
        assert not win.project_manager.can_undo_merge()
        assert not win.act_undo_merge_parts.isEnabled()
        assert not win.btn_undo_merge_parts_action.isVisible()
        assert win.table_model.rowCount() == 4

        print("[Pass] Section 35 Merge Parts Undo verified.")

        # --- Section 36: Version 2.5.2 Deep Refactoring & 25-Scenario Regressions ---
        print("\n--- Testing Section 36: Version 2.5.2 Refactoring & Regressions ---")

        # 36.1 Updater HTTP 403 web-redirect fallback & ETag cache
        import unittest.mock as _mock
        import updater as _upd_36

        _fake_cache = test_dir / "upd_cache_36.json"
        with _mock.patch.object(_upd_36, "_update_cache_path", return_value=_fake_cache):
            _resp_403 = _mock.MagicMock()
            _resp_403.status_code = 403
            _resp_403.headers = {"X-RateLimit-Reset": str(int(time.time()) + 600)}
            _resp_web = _mock.MagicMock()
            _resp_web.status_code = 200
            _resp_web.url = "https://github.com/AlexandrErmilin/Vision/releases/tag/v9.9.9"
            _resp_head = _mock.MagicMock()
            _resp_head.status_code = 200
            _resp_head.headers = {"Content-Length": "12345"}
            _fake_sess = _mock.MagicMock()
            _fake_sess.get.side_effect = [_resp_403, _resp_web]
            _fake_sess.head.return_value = _resp_head
            with _mock.patch("updater.requests.Session", return_value=_fake_sess):
                _w36 = _upd_36.UpdateCheckWorker()
                _got_upd = []
                _got_err = []
                _w36.update_available.connect(lambda info: _got_upd.append(info))
                _w36.check_failed.connect(lambda msg: _got_err.append(msg))
                _w36.run()
                assert not _got_err, f"Unexpected 403 fallback error: {_got_err}"
                assert len(_got_upd) == 1 and _got_upd[0].version == "9.9.9"

        # 36.2 attribute_model: ignore Проверка_проекта_*.csv, _tmp_undo_merge_*, basemaps/, case-insensitive LAS, GPKG custom layer
        s36_dir = test_dir / "sec36_proj"
        create_mock_tree_las(s36_dir / "t" / "t_0001.las")
        create_mock_tree_las(s36_dir / "a" / "a_0001.las")
        create_mock_tree_las(s36_dir / "t" / "t_0002.v2.las")
        (s36_dir / "_tmp_undo_merge_abc").mkdir(parents=True, exist_ok=True)
        create_mock_tree_las(s36_dir / "_tmp_undo_merge_abc" / "t_ghost.las")
        (s36_dir / "basemaps").mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(s36_dir / "basemaps" / "t_0001_ortho.jpg"), np.zeros((32, 32, 3), dtype=np.uint8))
        # Decoy report CSV alphabetically BEFORE s36_Tree_WGS.csv
        (s36_dir / "Проверка_проекта_2026.csv").write_text("Уровень;Категория\nОшибка;Тест\n", encoding="utf-8-sig")
        df_36 = pd.DataFrame([
            {"FileName": "t_0001.las", "LifeForm": "Дерево", "Species": "Сосна", "Diam_cm": 20.0, "Height_m": 12.0, "Crown_Area_m2": 5.0, "Status": "Особый статус", "Lat": 55.75, "Lon": 37.61, "photos": ""},
            {"FileName": "a_0001.las", "LifeForm": "Антропогенный объект", "Species": "", "Diam_cm": 0.0, "Height_m": 3.0, "Crown_Area_m2": 2.0, "Status": "Хорошее", "Lat": 55.751, "Lon": 37.611, "photos": ""},
            {"FileName": "t_0002.v2.las", "LifeForm": "Дерево", "Species": "Ель", "Diam_cm": 25.0, "Height_m": 14.0, "Crown_Area_m2": 6.0, "Status": "Хорошее", "Lat": 95.0, "Lon": 37.612, "photos": ""},
        ])
        df_36.to_csv(s36_dir / "s36_Tree_WGS.csv", index=False, encoding="utf-8-sig")
        if gpd is not None:
            from shapely.geometry import Point as _Pt36
            gdf_36 = gpd.GeoDataFrame(
                df_36.copy(),
                geometry=[_Pt36(37.61, 55.75), _Pt36(37.611, 55.751), _Pt36(37.612, 55.75)],
                crs="EPSG:4326",
            )
            gdf_36.to_file(str(s36_dir / "s36_Tree_WGS.gpkg"), driver="GPKG", layer="CustomLayer36")

        dm_36 = ProjectDataManager(s36_dir)
        assert dm_36.csv_path is not None and dm_36.csv_path.name == "s36_Tree_WGS.csv"
        assert "t_ghost.las" not in dm_36.las_index
        assert dm_36.get_las_path_for_row({"FileName": "T_0001.LAS"}) is not None
        assert not dm_36.get_photos_for_row({"FileName": "t_0001.las"}), "basemaps/ image must not be indexed as tree photo"
        if gpd is not None:
            assert dm_36.gpkg_layer_name == "CustomLayer36"
            wal_p = s36_dir / "s36_Tree_WGS.gpkg-wal"
            wal_p.write_bytes(b"stale")
            ok_s36, _ = dm_36.save_changes(dm_36.df.drop(columns=["geometry"], errors="ignore"))
            assert ok_s36
            assert not wal_p.exists(), "Stale .gpkg-wal sidecar must be removed on save"
            import pyogrio as _pyogrio_36
            assert "CustomLayer36" in [str(x[0]) for x in _pyogrio_36.list_layers(str(s36_dir / "s36_Tree_WGS.gpkg"))]

        # 36.3 project_validator: WGS84 bounds, _tmp_undo_merge_, no photo warning for 'a', dotted filename not orphan
        (s36_dir / ".vision_trash").mkdir(parents=True, exist_ok=True)
        rep_36 = validate_project(dm_36)
        msgs_36 = " | ".join(i.message for i in rep_36["issues"])
        assert "_tmp_undo_merge_abc" in msgs_36
        assert ".vision_trash" in msgs_36
        assert "вне диапазона WGS84" in msgs_36
        assert not any(i.filename == "a_0001.las" and "ни одной фотографии" in i.message for i in rep_36["issues"])
        assert not any(i.filename == "t_0002.v2.las" and "Неучтённый файл" in i.message for i in rep_36["issues"])

        # 36.4 scene_cloud_index: stale zeroed header bounds, NaN filtering, negative cell_size, stale dir cleanup
        from scene_cloud_index import build_scene_index as _bsi36, SceneCloudIndex as _SCI36, cleanup_old_format_indexes as _cleanup36
        bad_hdr_las = test_dir / "bad_hdr_scene.las"
        _hdr_b = laspy.LasHeader(point_format=3, version="1.2")
        _hdr_b.offsets = [0.0, 0.0, 0.0]
        _hdr_b.scales = [0.001, 0.001, 0.001]
        _las_b = laspy.LasData(_hdr_b)
        _las_b.x = np.array([0.0, 10.0, 20.0])
        _las_b.y = np.array([0.0, 10.0, 20.0])
        _las_b.z = np.array([0.0, 5.0, 10.0])
        _las_b.write(str(bad_hdr_las))
        _idx_cache_36 = test_dir / "idx_cache_36"
        _stale_dir = _idx_cache_36 / "stale_incomplete"
        _stale_dir.mkdir(parents=True, exist_ok=True)
        os.utime(_stale_dir, (time.time() - 3600, time.time() - 3600))
        assert _cleanup36(cache_root=_idx_cache_36) >= 1
        assert not _stale_dir.exists()
        _idx_dir_36 = _bsi36(bad_hdr_las, cache_root=_idx_cache_36, cell_size=-2.0)
        assert _idx_dir_36 is not None
        _sci_36 = _SCI36(_idx_dir_36)
        assert _sci_36.grid_nx >= 4 and _sci_36.cell_size > 0
        _q_pts, _, _ = _sci_36.query_cylinder_with_attrs(20.0, 20.0, 0.0, 1.0)
        assert len(_q_pts) == 1
        _sci_36.close()

        # 36.5 merge_parts_dialog: corrupt .las sets point_count=0 and load_error
        from merge_parts_dialog import _load_part_preview as _lpp36
        _corrupt_p = s36_dir / "corrupt_part.las"
        _corrupt_p.write_bytes(b"NOT_A_VALID_LAS_FILE")
        _dm_corrupt = ProjectDataManager(s36_dir)
        _it_bad = _lpp36(0, {"FileName": "corrupt_part.las"}, _dm_corrupt)
        assert _it_bad.point_count == 0 and bool(_it_bad.load_error)

        # 36.6 map_basemaps & map_styles: reject vector MBTiles (pbf) and update auto-labels on bin change
        import sqlite3 as _sq36
        from map_basemaps import MbtilesReader as _MbR36
        from map_styles import normalize_diameter_bins as _ndb36
        _vec_mb = test_dir / "vec_test.mbtiles"
        _c36 = _sq36.connect(str(_vec_mb))
        _c36.execute("CREATE TABLE tiles (zoom_level INT, tile_column INT, tile_row INT, tile_data BLOB)")
        _c36.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
        _c36.execute("INSERT INTO metadata VALUES ('format', 'pbf')")
        _c36.commit()
        _c36.close()
        _mb_rejected = False
        try:
            _MbR36(_vec_mb)
        except ValueError:
            _mb_rejected = True
        assert _mb_rejected, "MbtilesReader must reject vector pbf tiles"
        _bins36 = _ndb36([
            {"max_cm": 15.0, "color": "#111111", "label": "до 10 см"},
            {"max_cm": None, "color": "#222222", "label": "более 10 см"},
        ])
        assert _bins36[0]["label"] == "до 15 см" and _bins36[1]["label"] == "более 15 см"

        # 36.7 GUI: custom Status preserved in inspector & EditableDropdown Tab doesn't emit editingCommitted
        win.load_project(s36_dir)
        app.processEvents()
        win.select_source_row(0)
        app.processEvents()
        assert win.insp_status.currentText() == "Особый статус", (
            f"Expected custom Status preserved, got '{win.insp_status.currentText()}'"
        )
        from ui_common import EditableDropdown as _ED36
        _ed = _ED36(items=["Берёза", "Сосна"])
        _ed_committed = []
        _ed.editingCommitted.connect(lambda: _ed_committed.append(True))
        _ed.setText("Бер")
        _ed._show_popup_for_prefix("Бер", highlight_first=True)
        _tab_ev = QtGui.QKeyEvent(QtCore.QEvent.Type.KeyPress, QtCore.Qt.Key.Key_Tab, QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(_ed, _tab_ev)
        assert not _ed_committed, "Tab in EditableDropdown must not emit editingCommitted"
        _ed.deleteLater()

        print("[Pass] Section 36 Version 2.5.2 regressions verified.")

        if win.table_model:
            win.table_model.is_dirty = False
        win.close()

        print("\n" + "="*50)
        print("ALL VISION TESTS PASSED SUCCESSFULLY (100%)!")
        print("="*50)

    finally:
        if "win" in locals() and win is not None:
            try:
                if win.table_model:
                    win.table_model.is_dirty = False
                win.close()
            except Exception:
                pass
        shutil.rmtree(test_dir, ignore_errors=True)


if __name__ == '__main__':
    run_vision_tests()
