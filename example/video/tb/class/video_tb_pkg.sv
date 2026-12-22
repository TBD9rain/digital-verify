//==================================================================================================
//
//  Project : Video Verification Platform
//
//  Description
//
//  Additional info
//
//  Author  : TBD9rain
//
//==================================================================================================

package video_tb_pkg;

`include "uvm_macros.svh"
import uvm_pkg::*;

//  Shared by the testbench (module scope, through the package import) and by every class
//  below - declared once here so the two can never drift apart.
parameter int DATA_WIDTH = 8;
parameter int PIXEL_PER_CLOCK = 1;

`include "FrameConfig.sv"
`include "VideoConfig.sv"

`include "FrameData/FrameDataTxn.sv"
`include "FrameData/FrameDataDrv.sv"
`include "FrameData/FrameDataInMon.sv"
`include "FrameData/FrameDataOutMon.sv"
`include "FrameData/FrameDataInAgt.sv"
`include "FrameData/FrameDataOutAgt.sv"
`include "FrameData/FrameDataRefMdl.sv"
`include "FrameData/FrameDataScb.sv"
`include "FrameData/FrameDataScbFI.sv"
`include "FrameData/FrameDataCov.sv"
`include "FrameData/FrameDataEnv.sv"
`include "FrameData/FrameDataBaseSeq.sv"

`include "FrameRowCtrl/FrameRowCtrlTxn.sv"
`include "FrameRowCtrl/FrameRowCtrlOutMon.sv"
`include "FrameRowCtrl/FrameRowCtrlOutAgt.sv"
`include "FrameRowCtrl/FrameRowCtrlRefMdl.sv"
`include "FrameRowCtrl/FrameRowCtrlScb.sv"
`include "FrameRowCtrl/FrameRowCtrlEnv.sv"

`include "VideoBaseTest.sv"
`include "VideoScbTest.sv"
`include "VideoSmokeTest.sv"

endpackage
