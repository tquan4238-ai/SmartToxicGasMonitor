SMART TOXIC GAS & VENTILATION SYSTEM (Marvell Edition)
======================================================

Du an giao dien PyQt5 + Qt Designer thuc hien theo quy trinh video huong dan.

1. CAU TRUC THU MUC:
   - smart_gas_monitor.ui   : File giao dien Qt Designer (mo bang Qt Designer de chinh sua keo-tha)
   - resources.qrc          : File tai nguyen chua logo Marvell va cac icon trang thai
   - resources_rc.py        : File Python sinh ra tu lenh pyrcc5
   - ui_smart_gas_monitor.py: File Python giao dien sinh ra tu lenh pyuic5
   - main.py                : Chuong trinh chinh (dong ho, dieu khien quat/bom/den, che do AUTO/MANUAL, bieu do AI du doan)
   - assets/                : Logo Marvell va bo icon quat, bom phun suong, den canh bao
   - build_ui.bat           : Click dup de bien dich lai .ui va .qrc sau khi sua trong Qt Designer
   - run_app.bat            : Click dup de chay giao dien ngay lap tuc

2. CACH CHAY NHANH:
   - Click dup file run_app.bat
   - Hoac mo terminal tai thu muc nay va chay:
       python main.py

3. CACH CHINH SUA GIAO DIEN BANG QT DESIGNER:
   - Mo Qt Designer    - Chon File -> Open -> smart_gas_monitor.ui
   - Chinh sua xong thi luu lai (Ctrl + S)
   - Chay file build_ui.bat (hoac chay 2 lenh sau):
       python -m PyQt5.pyrcc_main resources.qrc -o resources_rc.py
       python -m PyQt5.uic.pyuic -x smart_gas_monitor.ui -o ui_smart_gas_monitor.py
   - Chay lai python main.py
