**Title:** Fragments added during `onCreate` are resumed too early; `Context.bindService(Intent, int, Executor, ServiceConnection)` is missing

Tested at commit `b87f0455`, Arch Linux x86_64.

### 1. Early `onStart`/`onResume` for fragments

`FragmentTransaction.addFragment` calls `fragment.onStart()` and `fragment.onResume()`
unconditionally, even while the activity is still in `onCreate`.

Effect: with SDK_INT below 29, androidx's `ReportFragment` moves the lifecycle to
RESUMED inside `ComponentActivity.onCreate`, and the next `registerForActivityResult`
throws:

```
java.lang.IllegalStateException: LifecycleOwner ...MainActivity is attempting to register
while current state is RESUMED. LifecycleOwners must call register before they are STARTED.
```

Proposed fix: `Activity` records whether it has started/resumed, and
`addFragment` only calls `onStart`/`onResume` when it has. The existing loops in
`Activity.onStart`/`onResume` pick up fragments added earlier.

### 2. Missing `bindService` overload (API 29)

```
java.lang.NoSuchMethodError: No virtual method bindService(Landroid/content/Intent;ILjava/util/concurrent/Executor;Landroid/content/ServiceConnection;)Z in class Landroid/content/Context;
```

Seen from Google Play services client code with `--sdk-int=30`.

Proposed fix: add it to `Context`, forwarding to the existing `bindService` and
running `onServiceConnected` on the executor. (Written without a lambda, because
`dx` rejects `invokedynamic` here.)

### How it was checked

A minimal app that adds a framework fragment in `onCreate` and calls the new overload:

| | before | after |
|---|---|---|
| fragment resumed during `onCreate` | yes | no |
| fragment resumed after `onResume` | yes | yes |
| `bindService` with executor | `NoSuchMethodError` | returns |

Not covered: fragments added between `onStart` and `onResume` in other ways, `onPause`/`onStop`
transitions, and whether the `ServiceConnection` callback fires for a real service.
The project's own tests were not run.

Patch: `atl-lifecycle-bindservice.patch`. It was prepared with the help of an AI assistant.

### Other gaps seen with the same app (not fixed)

- `Context.getAttributionSource()` (with `--sdk-int=33`)
- `AppOpsManager.checkOpNoThrow(String, int, String)` (with `--sdk-int=30`)
- `ANDROID_APP_DATA_DIR` default: parent directories are not created
- A very short APK path such as `/tmp/app.apk` aborts with `std::out_of_range`
  in `OatFileManager::OpenDexFilesFromOat`
