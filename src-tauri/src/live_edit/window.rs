//! The windows that take the pointer for a drag.
//!
//! They are layered: a pixel with no alpha is neither drawn nor clickable, so
//! the inside of the capture region stays with the player. They never take the
//! keyboard from it either.

use std::sync::Once;

use windows::core::{w, PCWSTR};
use windows::Win32::Foundation::{COLORREF, HWND, LPARAM, LRESULT, POINT, SIZE, WPARAM};
use windows::Win32::Graphics::Gdi::{
    CreateCompatibleDC, CreateDIBSection, DeleteDC, DeleteObject, SelectObject, AC_SRC_ALPHA,
    AC_SRC_OVER, BITMAPINFO, BITMAPINFOHEADER, BI_RGB, BLENDFUNCTION, DIB_RGB_COLORS,
};
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::UI::Input::KeyboardAndMouse::{ReleaseCapture, SetCapture};
use windows::Win32::UI::WindowsAndMessaging::{
    CreateWindowExW, DefWindowProcW, DestroyWindow, GetWindowLongPtrW, LoadCursorW, RegisterClassW,
    SetCursor, SetWindowLongPtrW, SetWindowPos, ShowWindow, UpdateLayeredWindow, WindowFromPoint,
    CS_DBLCLKS, GWLP_USERDATA, HWND_TOPMOST, IDC_SIZEALL, IDC_SIZENESW, IDC_SIZENS, IDC_SIZENWSE,
    IDC_SIZEWE, MA_NOACTIVATE, SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SW_HIDE, SW_SHOWNOACTIVATE,
    ULW_ALPHA, WM_CAPTURECHANGED, WM_LBUTTONDBLCLK, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEACTIVATE,
    WM_MOUSEMOVE, WM_SETCURSOR, WNDCLASSW, WS_EX_LAYERED, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW,
    WS_EX_TOPMOST, WS_POPUP,
};

use super::frame::{Grab, Picture};
use super::{Handle, Pointer};
use crate::capture_exclusion;
use crate::overlay_window::cursor_position;

const CLASS: PCWSTR = w!("MeowcalLiveEdit");

/// A window over one of the things that can be dragged. It goes with this value.
pub struct Layer(HWND);

impl Layer {
    pub fn new(handle: Handle) -> Result<Self, String> {
        static REGISTER: Once = Once::new();
        unsafe {
            let module = GetModuleHandleW(None).map_err(|error| error.to_string())?;
            REGISTER.call_once(|| {
                RegisterClassW(&WNDCLASSW {
                    style: CS_DBLCLKS,
                    lpfnWndProc: Some(on_message),
                    hInstance: module.into(),
                    lpszClassName: CLASS,
                    ..Default::default()
                });
            });
            let hwnd = CreateWindowExW(
                WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
                CLASS,
                PCWSTR::null(),
                WS_POPUP,
                0,
                0,
                0,
                0,
                None,
                None,
                Some(module.into()),
                None,
            )
            .map_err(|error| error.to_string())?;
            SetWindowLongPtrW(hwnd, GWLP_USERDATA, handle as isize);
            // A dragged frame crosses the region that is still being read.
            capture_exclusion::exclude(hwnd, true);
            Ok(Self(hwnd))
        }
    }

    pub fn draw(&self, picture: &Picture) -> Result<(), String> {
        let (width, height) = (picture.at.width, picture.at.height);
        let header = BITMAPINFO {
            bmiHeader: BITMAPINFOHEADER {
                biSize: size_of::<BITMAPINFOHEADER>() as u32,
                biWidth: width,
                // Negative, so the first row is the top one.
                biHeight: -height,
                biPlanes: 1,
                biBitCount: 32,
                biCompression: BI_RGB.0,
                ..Default::default()
            },
            ..Default::default()
        };
        let blend = BLENDFUNCTION {
            BlendOp: AC_SRC_OVER as u8,
            SourceConstantAlpha: 255,
            AlphaFormat: AC_SRC_ALPHA as u8,
            ..Default::default()
        };
        unsafe {
            let mut bits = std::ptr::null_mut();
            let bitmap = CreateDIBSection(None, &header, DIB_RGB_COLORS, &mut bits, None, 0)
                .map_err(|error| error.to_string())?;
            // The bitmap holds width * height four-byte pixels, as many as these.
            std::ptr::copy_nonoverlapping(
                picture.pixels.as_ptr(),
                bits.cast::<u32>(),
                picture.pixels.len(),
            );
            let memory = CreateCompatibleDC(None);
            let previous = SelectObject(memory, bitmap.into());
            let drawn = UpdateLayeredWindow(
                self.0,
                None,
                Some(&POINT {
                    x: picture.at.x,
                    y: picture.at.y,
                }),
                Some(&SIZE {
                    cx: width,
                    cy: height,
                }),
                Some(memory),
                Some(&POINT::default()),
                COLORREF(0),
                Some(&blend),
                ULW_ALPHA,
            );
            SelectObject(memory, previous);
            let _ = DeleteDC(memory);
            let _ = DeleteObject(bitmap.into());
            drawn.map_err(|error| error.to_string())
        }
    }

    pub fn show(&self) {
        let _ = unsafe { ShowWindow(self.0, SW_SHOWNOACTIVATE) };
        self.raise();
    }

    pub fn hide(&self) {
        let _ = unsafe { ShowWindow(self.0, SW_HIDE) };
    }

    pub fn raise(&self) {
        let _ = unsafe {
            SetWindowPos(
                self.0,
                Some(HWND_TOPMOST),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
        };
    }

    /// Whether a click at this point reaches the window.
    pub fn is_at(&self, (x, y): (i32, i32)) -> bool {
        unsafe { WindowFromPoint(POINT { x, y }) == self.0 }
    }
}

impl Drop for Layer {
    fn drop(&mut self) {
        let _ = unsafe { DestroyWindow(self.0) };
    }
}

unsafe extern "system" fn on_message(
    hwnd: HWND,
    message: u32,
    wparam: WPARAM,
    lparam: LPARAM,
) -> LRESULT {
    let handle = match unsafe { GetWindowLongPtrW(hwnd, GWLP_USERDATA) } {
        value if value == Handle::Region as isize => Handle::Region,
        _ => Handle::Plate,
    };
    // Nothing of the drag may be borrowed around these calls: they send the
    // window another message before they return.
    let tell = |pointer: Pointer| {
        if let Some(point) = cursor_position() {
            super::on_pointer(handle, pointer, point);
        }
    };
    match message {
        WM_MOUSEACTIVATE => return LRESULT(MA_NOACTIVATE as isize),
        WM_SETCURSOR => {
            let grab = cursor_position().map_or(Grab::Move, |point| super::grab(handle, point));
            let shape = match grab {
                Grab::Move => IDC_SIZEALL,
                Grab::Resize(0, _) => IDC_SIZENS,
                Grab::Resize(_, 0) => IDC_SIZEWE,
                Grab::Resize(horizontal, vertical) if horizontal == vertical => IDC_SIZENWSE,
                Grab::Resize(..) => IDC_SIZENESW,
            };
            unsafe { SetCursor(LoadCursorW(None, shape).ok()) };
            return LRESULT(1);
        }
        WM_LBUTTONDOWN => {
            tell(Pointer::Down);
            unsafe { SetCapture(hwnd) };
        }
        WM_MOUSEMOVE => tell(Pointer::Moved),
        WM_LBUTTONUP => {
            tell(Pointer::Up);
            let _ = unsafe { ReleaseCapture() };
        }
        WM_LBUTTONDBLCLK => tell(Pointer::DoubleClick),
        // Also follows every ReleaseCapture, when the drag is already over.
        WM_CAPTURECHANGED => tell(Pointer::Lost),
        _ => return unsafe { DefWindowProcW(hwnd, message, wparam, lparam) },
    }
    LRESULT(0)
}
