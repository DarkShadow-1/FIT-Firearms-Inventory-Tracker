package android.print;

import android.os.CancellationSignal;
import android.os.ParcelFileDescriptor;

import java.io.File;

/**
 * Writes a web page's print output straight to a PDF file (FIT's PDF engine on Android).
 *
 * The print callbacks' constructors are not public, so this class lives in the android.print
 * package. If a future Android refuses that, FIT reports the error and the Print button
 * (Android's print dialog → Save as PDF) still works.
 */
public final class FitPdfWriter {
    public interface Done {
        void finished(String error);     // null when the PDF was written
    }

    private FitPdfWriter() {
    }

    public static void write(final PrintDocumentAdapter adapter, PrintAttributes attrs, final File out,
                             final Done done) {
        adapter.onStart();
        adapter.onLayout(null, attrs, null, new PrintDocumentAdapter.LayoutResultCallback() {
            @Override
            public void onLayoutFinished(PrintDocumentInfo info, boolean changed) {
                final ParcelFileDescriptor pfd;
                try {
                    pfd = ParcelFileDescriptor.open(out, ParcelFileDescriptor.MODE_CREATE
                            | ParcelFileDescriptor.MODE_TRUNCATE | ParcelFileDescriptor.MODE_READ_WRITE);
                } catch (Exception e) {
                    done.finished(String.valueOf(e));
                    return;
                }
                adapter.onWrite(new PageRange[]{PageRange.ALL_PAGES}, pfd, new CancellationSignal(),
                        new PrintDocumentAdapter.WriteResultCallback() {
                            @Override
                            public void onWriteFinished(PageRange[] pages) {
                                close(pfd);
                                adapter.onFinish();
                                done.finished(null);
                            }

                            @Override
                            public void onWriteFailed(CharSequence error) {
                                close(pfd);
                                adapter.onFinish();
                                done.finished("write failed: " + error);
                            }

                            @Override
                            public void onWriteCancelled() {
                                close(pfd);
                                adapter.onFinish();
                                done.finished("cancelled");
                            }
                        });
            }

            @Override
            public void onLayoutFailed(CharSequence error) {
                adapter.onFinish();
                done.finished("layout failed: " + error);
            }

            @Override
            public void onLayoutCancelled() {
                adapter.onFinish();
                done.finished("cancelled");
            }
        }, null);
    }

    private static void close(ParcelFileDescriptor pfd) {
        try {
            pfd.close();
        } catch (Exception ignored) {
        }
    }
}
