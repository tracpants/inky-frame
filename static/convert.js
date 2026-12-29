'use strict';
const SENDABLE = /\.(jpe?g|png|webp|gif|bmp)$/i;

// Formats the frame can't read (HEIC dragged in from a Mac) become JPEG if the browser can open them
async function sendable(file) {
  if (SENDABLE.test(file.name)) return file;
  const image = await createImageBitmap(file);
  const canvas = document.createElement('canvas');
  canvas.width = image.width;
  canvas.height = image.height;
  canvas.getContext('2d').drawImage(image, 0, 0);
  const blob = await new Promise(done => canvas.toBlob(done, 'image/jpeg', 0.93));
  return new File([blob], file.name.replace(/\.[^.]*$/, '') + '.jpg', { type: 'image/jpeg' });
}
