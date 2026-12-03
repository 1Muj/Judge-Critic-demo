"""Small standard-library helpers for the Mac and Windows review runners."""
import os,signal,subprocess

def child_options():
 return {'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}

def terminate_tree(pid,hard=False):
 if os.name=='nt':
  command=['taskkill','/PID',str(pid),'/T']+(['/F'] if hard else [])
  subprocess.run(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
 else:
  try:os.killpg(pid,signal.SIGKILL if hard else signal.SIGTERM)
  except ProcessLookupError:pass

def windows_identity(pid):
 if os.name!='nt':return None
 import ctypes
 from ctypes import wintypes
 kernel=ctypes.WinDLL('kernel32',use_last_error=True)
 kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
 kernel.GetProcessTimes.argtypes=[wintypes.HANDLE]+[ctypes.POINTER(wintypes.FILETIME)]*4;kernel.GetProcessTimes.restype=wintypes.BOOL
 kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)];kernel.GetExitCodeProcess.restype=wintypes.BOOL
 kernel.CloseHandle.argtypes=[wintypes.HANDLE]
 handle=kernel.OpenProcess(0x1000,False,pid)
 if not handle:return None
 try:
  created,exited,kern,user=[wintypes.FILETIME() for _ in range(4)];code=wintypes.DWORD()
  if not kernel.GetProcessTimes(handle,ctypes.byref(created),ctypes.byref(exited),ctypes.byref(kern),ctypes.byref(user)):return None
  if not kernel.GetExitCodeProcess(handle,ctypes.byref(code)) or code.value!=259:return None
  return (created.dwHighDateTime<<32)|created.dwLowDateTime
 finally:kernel.CloseHandle(handle)
